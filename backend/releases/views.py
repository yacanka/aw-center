from django.utils import timezone
from django.db import transaction

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ReleaseNote, ReleaseNoteSeen
from .serializers import BulkSeenSerializer, ReleaseNoteSerializer


class ReleaseNoteHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from rest_framework.pagination import PageNumberPagination
        notes = ReleaseNote.objects.filter(is_active=True).prefetch_related("items")
        if version := request.query_params.get("version", "").strip():
            notes = notes.filter(version__icontains=version[:32])
        if kind := request.query_params.get("type"):
            notes = notes.filter(items__item_type=kind).distinct()
        pager = PageNumberPagination()
        pager.page_size = 20
        page = pager.paginate_queryset(notes.order_by("-published_at", "-pk"), request, view=self)
        return pager.get_paginated_response(ReleaseNoteSerializer(page, many=True).data)


class UnseenReleaseNotesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = ReleaseNote.objects.filter(is_active=True).order_by("-published_at", "-id")

        seen = dict(
            ReleaseNoteSeen.objects.filter(user=request.user)
            .values_list("release_note_id", "acknowledged_at")
        )

        unseen = [
            note for note in qs
            if note.id not in seen or (note.requires_ack and seen[note.id] is None)
        ]

        if not unseen:
            return Response(status=204)

        # Required notes must each be presented and explicitly acknowledged.
        latest = next((note for note in unseen if note.requires_ack), unseen[0])
        mark_seen_ids = [latest.id] if latest.requires_ack else [note.id for note in unseen]

        return Response({
            "latest": ReleaseNoteSerializer(latest).data,
            "mark_seen_ids": mark_seen_ids
        })


class MarkSeenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, note_id: int):
        note = ReleaseNote.objects.filter(id=note_id, is_active=True).first()
        if not note:
            return Response({"detail": "Release note not found."}, status=status.HTTP_404_NOT_FOUND)

        obj, created = ReleaseNoteSeen.objects.get_or_create(
            user=request.user,
            release_note=note,
        )

        return Response({"ok": True, "created": created})


class AcknowledgeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, note_id: int):
        note = ReleaseNote.objects.filter(id=note_id, is_active=True).first()
        if not note:
            return Response({"detail": "Release note not found."}, status=status.HTTP_404_NOT_FOUND)

        obj, _ = ReleaseNoteSeen.objects.get_or_create(
            user=request.user,
            release_note=note,
        )

        obj.acknowledged_at = timezone.now()

        obj.save(update_fields=["acknowledged_at"])
        return Response({"ok": True})


class BulkSeenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = BulkSeenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data["ids"]
        if not ids:
            return Response({"ok": True, "created": 0})

        created_count = 0
        # SQLite uses BEGIN IMMEDIATE: acquire the writer lock before reading
        # existing rows, avoiding a read-to-write lock upgrade under contention.
        with transaction.atomic():
            note_ids = ReleaseNote.objects.filter(
                id__in=ids, is_active=True
            ).order_by("id").values_list("id", flat=True)
            existing = set(
                ReleaseNoteSeen.objects.filter(
                    user=request.user, release_note_id__in=ids
                ).values_list("release_note_id", flat=True)
            )
            for note_id in note_ids:
                if note_id in existing:
                    continue
                # get_or_create resolves unique-key races on PostgreSQL too;
                # its created flag keeps the count exact for this request.
                _, created = ReleaseNoteSeen.objects.get_or_create(
                    user=request.user, release_note_id=note_id
                )
                created_count += int(created)

        return Response({
            "ok": True,
            "created": created_count
        })
