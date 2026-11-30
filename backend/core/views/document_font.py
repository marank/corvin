from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.views import APIView

from core.services.fonts import CONTENT_TYPES, installed_fonts


class DocumentFontView(APIView):
    """A font file from the server, for HTML previews of document templates."""

    @extend_schema(responses={(200, "font/ttf"): OpenApiTypes.BINARY})
    def get(self, request: Request, key: str) -> FileResponse:
        path = installed_fonts().get(key)
        if path is None:
            raise Http404
        response = FileResponse(path.open("rb"), content_type=CONTENT_TYPES[path.suffix.lower()])
        response["Cache-Control"] = "private, max-age=86400"
        return response
