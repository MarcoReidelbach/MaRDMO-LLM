'''The add-on's URLs; a site includes them, e.g. ``path('mardmo-llm/', include('mardmo_llm.urls'))``.'''
from django.urls import path

from . import views

app_name = 'mardmo_llm'

urlpatterns = [
    path('projects/<int:project_id>/runs/<str:run_id>/', views.run, name='run'),
    path('deleted/', views.deleted, name='deleted'),
]
