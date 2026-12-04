"""Publishing finished videos to platforms.

types.py     the PublishProvider interface and the platform catalog
youtube.py   the YouTube provider (Google sign-in and resumable uploads)
registry.py  which providers exist; add TikTok or Instagram here when they are written
service.py   the publish queue: create, upload in the background, retry
oauth.py     the sign-in round trip (state, redirect back to the app)
defaults.py  title, description and tags prefilled from the packaging step
"""
