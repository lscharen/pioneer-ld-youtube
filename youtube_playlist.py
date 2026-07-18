"""Fetch a YouTube playlist and expose it as an ordered list of LaserDisc
"chapters" (1-indexed, matching the LD-V8000 CH command's addressing)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import List, Optional

import requests

API_URL = "https://www.googleapis.com/youtube/v3/playlistItems"


@dataclass
class Chapter:
    number: int          # 1-indexed, addressed by the "nCH" command
    video_id: str
    title: str


class PlaylistError(Exception):
    pass


def fetch_playlist_chapters(playlist_id: str, api_key: Optional[str] = None) -> List[Chapter]:
    """Return every video in a public YouTube playlist, in playlist order,
    numbered starting at 1 to mimic LaserDisc chapter numbering."""
    api_key = api_key or os.environ.get("YOUTUBE_API_KEY")
    if not api_key:
        raise PlaylistError(
            "No YouTube Data API key found. Set the YOUTUBE_API_KEY environment "
            "variable or pass api_key=... explicitly."
        )

    chapters: List[Chapter] = []
    page_token = None

    while True:
        params = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": 50,
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token

        resp = requests.get(API_URL, params=params, timeout=15)
        if resp.status_code != 200:
            raise PlaylistError(
                f"YouTube API request failed ({resp.status_code}): {resp.text}"
            )
        data = resp.json()

        for item in data.get("items", []):
            snippet = item["snippet"]
            video_id = snippet.get("resourceId", {}).get("videoId")
            if not video_id:
                continue
            # Skip removed/private videos, which YouTube reports with this title.
            if snippet.get("title") in ("Deleted video", "Private video"):
                continue
            chapters.append(
                Chapter(
                    number=len(chapters) + 1,
                    video_id=video_id,
                    title=snippet.get("title", video_id),
                )
            )

        page_token = data.get("nextPageToken")
        if not page_token:
            break

    if not chapters:
        raise PlaylistError(f"Playlist {playlist_id!r} contained no playable videos.")

    return chapters
