'''One pass: a conversation with tool calls until the pass's submit tool is called and accepted.

The loop is written out (not the SDK's tool runner) because the pipeline
needs to see every step: it keeps the IDs the tools return, judges a
submitted result and sends the problems back as the submit tool's
result (the repair rounds), and books the usage of every response.
The relate pass writes its result into a draft (:mod:`mardmo_llm.draft`):
its tools are run by the pass itself (*local*), and the submit tool only
says that the draft is complete (*collect* gives the result).
A pass that reaches its most requests while a submitted result is being
repaired ends with that result and the problems left in it, as when the
repair rounds are used up; without a submitted result it fails.
Forcing a tool is refused by the newest models, so a pass that ends
without its submit tool is reminded (twice at most).
Every call is checked against its tool's schema before it runs
(:func:`~mardmo_llm.tools.validators`): a call that does not match is sent
back as an error and nothing is done, whatever endpoint answered.
An answer cut off at ``max_tokens`` (a model that thinks too long before it
answers) is asked again one effort level lower, down to ``low``; only that
request is lowered, the next one of the pass has the pass's effort again.
'''
import copy

from .config import EFFORTS
from .prompts import REMIND, REPAIR
from .tools import DRAFT_TOOLS, SUBMIT_TOOLS, validators


class PassError(RuntimeError):
    '''A pass that cannot finish: a refusal, a truncated answer, too many turns.'''


def _blocks(response, kind):
    return [block for block in response.get('content', []) if block.get('type') == kind]


def _summary(arguments):
    '''What a call of a draft tool did, for the record of the tool calls: IDs, not whole items.'''
    summary = {}
    if 'items' in arguments:
        summary['items'] = [item.get('id') if isinstance(item, dict) else None for item in arguments['items'] or []]
    if 'claims' in arguments:
        summary['claims'] = len(arguments['claims'] or [])
    if 'ids' in arguments:
        summary['ids'] = arguments['ids']
    return summary


def _send(name, request, backend, ledger, log):
    '''One request of the pass *name*, asked again with less effort while its answer is cut off at max_tokens.'''
    while True:
        response = backend.send(request)
        ledger.record(name, response.get('usage'), response.get('seconds', 0.0))
        effort = (request.get('output_config') or {}).get('effort')
        if response.get('stop_reason') != 'max_tokens' or effort not in EFFORTS[1:]:
            return response
        lower = EFFORTS[EFFORTS.index(effort) - 1]
        log(f'{name}: the answer was cut off at max_tokens, asked again with effort {lower}')
        request = {**request, 'output_config': {**request['output_config'], 'effort': lower}}


def run_pass(name, request, backend, toolbox, ledger, submit, judge=None, rounds=0, turns=40, local=None,
             collect=None, log=None):
    '''Run the pass *name* from its first *request* until *submit* is called and accepted.

    Args:
        judge:  A function of the submitted input that returns the problems
                found in it (sentences); ``None`` accepts every result.
        rounds: How often a result with problems is sent back for repair.
        turns:  The most requests of the pass.  A result submitted before is kept then, with its repairs so far.
        local:  Tools of this pass, run by the pass: ``{name: function of the input -> (text, is_error)}``.
        collect: A function of the submit tool's input that returns the result (default: the input).
        log:    Where a request asked again with less effort is told (default: nowhere).

    Returns:
        ``(result, problems, messages)``: the last submitted input, the
        problems the judge still finds in it (empty if it was accepted),
        and the conversation.

    Raises:
        PassError: The model declined, an answer was cut off, or no result was submitted.
    '''
    request = copy.deepcopy(request)
    messages = request['messages']
    checks = validators(request.get('tools') or [])
    reminders, last = 0, None
    for _turn in range(turns):
        response = _send(name, request, backend, ledger, log or (lambda text: None))
        stop = response.get('stop_reason')
        if stop == 'refusal':
            details = response.get('stop_details') or {}
            raise PassError(f'{name}: the model declined ({details.get("category") or "no category"}).')
        uses = _blocks(response, 'tool_use')
        if stop == 'max_tokens':
            raise PassError(f'{name}: the answer was cut off at max_tokens.')
        messages.append({'role': 'assistant', 'content': response['content']})
        if stop == 'pause_turn':
            continue
        if not uses:
            if reminders >= 2:
                raise PassError(f'{name}: the model ended without {submit}.')
            reminders += 1
            messages.append({'role': 'user', 'content': [{'type': 'text', 'text': REMIND.format(tool=submit)}]})
            continue
        results, submitted = [], None
        for use in uses:
            arguments = use.get('input') or {}
            problem = checks[use['name']](arguments) if use['name'] in checks else None
            if problem is not None:
                results.append({'type': 'tool_result', 'tool_use_id': use['id'], 'is_error': True,
                                'content': f'The input of {use["name"]} does not match its schema: {problem}. Nothing '
                                           f'was done; call {use["name"]} again with a valid input.'})
                toolbox.calls.append({'tool': use['name'], 'input': 'rejected: does not match the schema'})
                continue
            if use['name'] == submit:
                submitted = use
                continue
            if use['name'] in SUBMIT_TOOLS:
                text, error = f'This pass ends with {submit}, not {use["name"]}.', True
            elif use['name'] in (local or {}):
                text, error = local[use['name']](use.get('input') or {})
                toolbox.calls.append({'tool': use['name'], 'input': _summary(use.get('input') or {})})
            elif use['name'] in DRAFT_TOOLS:
                text, error = f'{use["name"]} belongs to the relate pass; this pass ends with {submit}.', True
            else:
                text, error = toolbox.run(use['name'], use.get('input') or {})
            results.append({'type': 'tool_result', 'tool_use_id': use['id'], 'content': text,
                            **({'is_error': True} if error else {})})
        if submitted is not None:
            last = submitted.get('input') or {}
            result = collect(last) if collect else last
            problems = judge(result) if judge else []
            if not problems or rounds <= 0:
                results.append({'type': 'tool_result', 'tool_use_id': submitted['id'], 'content': 'Received.'})
                messages.append({'role': 'user', 'content': results})
                return result, problems, messages
            rounds -= 1
            results.append({'type': 'tool_result', 'tool_use_id': submitted['id'], 'is_error': True,
                            'content': REPAIR.format(problems='\n'.join(f'- {problem}' for problem in problems))})
        messages.append({'role': 'user', 'content': results})
    if last is None:
        raise PassError(f'{name}: no result after {turns} requests.')
    if not submitted:
        # repaired since it was submitted: the draft as it is now, judged again
        result = collect(last) if collect else last
        problems = judge(result)
    if log:
        log(f'{name}: {turns} requests used up, the result is kept with {len(problems)} problems left')
    return result, problems, messages
