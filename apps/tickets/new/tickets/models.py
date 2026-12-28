from django.db import models


class Ticket(models.Model):
    internal_memo = models.TextField(null=True, blank=True)
