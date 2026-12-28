from django.urls import path

from tickets import views

urlpatterns = [
    path("health", views.health),
    path("tickets", views.create),
    path("tickets/<int:pk>", views.detail),
]
