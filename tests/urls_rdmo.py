'''URLs of an RDMO app with MaRDMO and the add-on, as the READMEs say.'''
from django.urls import include, path
from rdmo.core.views import home

urlpatterns = [
    path('', home, name='home'),
    path('', include('rdmo.core.urls')),
    path('api/v1/', include('rdmo.core.urls.v1')),
    path('services/', include('MaRDMO.urls')),
    path('mardmo-llm/', include('mardmo_llm.urls')),
]
