import json
import logging
import os
from functools import wraps

from django.db import DatabaseError
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from .models import Ticket

log = logging.getLogger("tickets")


def answers_json(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except Ticket.DoesNotExist:
            return JsonResponse({"error": "ticket not found"}, status=404)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        except DatabaseError as exc:
            log.exception("database error")
            return JsonResponse({"error": f"{type(exc).__name__}: {exc}"}, status=500)
    return wrapped


def requested(request):
    body = json.loads(request.body)
    if (not isinstance(body, dict) or set(body) != {"internal_memo"}
            or not isinstance(body["internal_memo"], (str, type(None)))):
        raise ValueError('expected {"internal_memo": string or null}')
    return body["internal_memo"]


def shown(ticket, status=200):
    return JsonResponse({"id": ticket.pk, "internal_memo": ticket.internal_memo}, status=status)


@require_http_methods(["GET"])
def health(request):
    """Does not touch the database. The instance tells the caller that it started this server."""
    return JsonResponse({"instance": os.environ.get("TICKETS_INSTANCE")})


@require_http_methods(["POST"])
@answers_json
def create(request):
    return shown(Ticket.objects.create(internal_memo=requested(request)), status=201)


@require_http_methods(["GET", "PUT"])
@answers_json
def detail(request, pk):
    if request.method == "GET":
        return shown(Ticket.objects.get(pk=pk))
    value = requested(request)
    ticket = Ticket.objects.get(pk=pk)
    ticket.internal_memo = value
    ticket.save(update_fields=["internal_memo"])
    return shown(ticket)
