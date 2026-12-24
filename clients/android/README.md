# Carender Android client (skeleton)

**Skeleton only - not runnable yet.** This folder is a minimal placeholder, not an Android app.
There is no platform runner, no API client, no authentication, no uploads and no 3D viewer here.

## Intended future stack

- **Flutter (Dart)** with Material 3 widgets, matching the Caromputer client convention.
- Generated Android runner files (`android/` Gradle project) added later with
  `flutter create --platforms=android .`.
- Future local secure storage through the Android Keystore for any session/token credential.
- Optional future push notifications and background upload support handled by dedicated plugins.

## How it will use Carender later

When Carender exposes a Django API, the Android app will call it over HTTPS (for example against
the Carender Render hostname) for gallery browsing, profiles, projects, posts, uploads, downloads
and marketplace flows. The API/auth boundary decision is still pending; mobile will most likely
use a token-based flow with credentials stored in the Android Keystore rather than in code or
plain preferences. Media, paid content and 3D files will be fetched only through authenticated
Carender endpoints so the backend keeps enforcing visibility and purchase rules.

## Files

- `pubspec.yaml` - placeholder Flutter package metadata.
- `lib/main.dart` - static Carender placeholder screen; makes no network calls.
