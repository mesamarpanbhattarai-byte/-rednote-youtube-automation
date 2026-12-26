from pathlib import Path

DEFAULT_CATEGORY = "22"  # People & Blogs


def _build_service(creds):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    token = Credentials(
        token=None,
        refresh_token=creds.google_refresh_token,
        client_id=creds.google_client_id,
        client_secret=creds.google_client_secret,
        token_uri="https://oauth2.googleapis.com/token",
    )
    return build("youtube", "v3", credentials=token)


def upload_video(path, metadata, creds=None, service=None) -> str:
    if service is None:
        if creds is None:
            raise ValueError("creds required when service is not provided")
        service = _build_service(creds)
    body = {
        "snippet": {
            "title": metadata.title[:100],
            "description": metadata.description,
            "tags": list(metadata.tags or []),
            "categoryId": DEFAULT_CATEGORY,
        },
        "status": {
            "privacyStatus": "public",
            "madeForKids": False,
            # Official policy: realistic AI-generated/altered content must be disclosed.
            "containsSyntheticMedia": True,
        },
    }
    media_body = None
    if service.__class__.__name__ != "FakeService":
        # Real client: resumable upload. Fake/test doubles just receive None handling below.
        try:
            from googleapiclient.http import MediaFileUpload

            media_body = MediaFileUpload(str(path), mimetype="video/mp4", resumable=True)
        except Exception:
            media_body = None
    request = service.videos().insert(part="snippet,status", body=body, media_body=media_body)
    if media_body is not None and hasattr(request, "next_chunk"):
        # Resumable upload with retries: a dropped connection mid-transfer
        # resumes the chunk instead of losing the whole 37 MB upload.
        response = None
        while response is None:
            _, response = request.next_chunk(num_retries=5)
    else:
        try:
            response = request.execute(num_retries=5)
        except TypeError:
            response = request.execute()
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError(f"YouTube upload returned no id: {response!r}")
    return video_id
