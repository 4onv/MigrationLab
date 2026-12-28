from django.db import models


class Ticket(models.Model):
    memo = models.TextField(null=True, blank=True)
