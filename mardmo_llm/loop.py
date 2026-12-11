'''One pass: a conversation with tool calls until the pass's submit tool is called and accepted.

The loop is written out (not the SDK's tool runner) because the pipeline
needs to see every step: it keeps the IDs the tools return, judges a
submitted result and sends the problems back as the submit tool's
result (the repair rounds), and books the usage of every response.
Forcing a tool is refused by the newest models, so a pass that ends
without its submit tool is reminded (twice at most).
'''
import copy

from .prompts import REMIND, REPAIR
from .tools import SUBMIT_TOOLS


class PassError(RuntimeError):
    '''A pass that cannot finish: a refusal, a truncated answer, too many turns.'''


def _blocks(response, kind):
    return [block for block in response.get('content', []) if block.get('type') == kind]


def run_pass(name, request, backend, toolbox, ledger, submit, judge=None, rounds=0, turns=40):
    '''Run the pass *name* from its first *request* until *submit* is called and accepted.

    Args:
        judge:  A function of the submitted input that returns the problems
                found in it (sentences); ``None`` accepts every result.
        rounds: How often a result with problems is sent back for repair.
        turns:  The most requests of the pass.

    Returns:
        ``(result, problems, messages)``: the last submitted input, the
        problems the judge still finds in it (empty if it was accepted),
        and the conversation.
    '''
    request = copy.deepcopy(request)
    messages = request['messages']
    reminders = 0
    for _turn in range(turns):
        response = backend.send(request)
        ledger.record(name, response.get('usage'), response.get('seconds', 0.0))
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
            if use['name'] == submit:
                submitted = use
                continue
            if use['name'] in SUBMIT_TOOLS:
                text, error = f'This pass ends with {submit}, not {use["name"]}.', True
            else:
                text, error = toolbox.run(use['name'], use.get('input') or {})
            results.append({'type': 'tool_result', 'tool_use_id': use['id'], 'content': text,
                            **({'is_error': True} if error else {})})
        if submitted is not None:
            result = submitted.get('input') or {}
            problems = judge(result) if judge else []
            if not problems or rounds <= 0:
                results.append({'type': 'tool_result', 'tool_use_id': submitted['id'], 'content': 'Received.'})
                messages.append({'role': 'user', 'content': results})
                return result, problems, messages
            rounds -= 1
            results.append({'type': 'tool_result', 'tool_use_id': submitted['id'], 'is_error': True,
                            'content': REPAIR.format(problems='\n'.join(f'- {problem}' for problem in problems))})
        messages.append({'role': 'user', 'content': results})
    raise PassError(f'{name}: no result after {turns} requests.')
