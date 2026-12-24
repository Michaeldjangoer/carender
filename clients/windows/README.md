# Carender Windows client (skeleton)

**Skeleton only - not runnable yet.** This folder is a minimal placeholder, not a Windows app.
There is no native runner, no API client, no authentication, no uploads and no 3D viewer here.

## Intended future stack

- **Flutter (Dart) desktop** with Material 3 widgets, matching the Caromputer client convention.
- Generated Windows runner files (`windows/` CMake/Visual Studio project) added later on a
  Windows machine with the Flutter desktop toolchain via `flutter create --platforms=windows .`.
- Future secure credential storage through Windows Credential Manager (or an equivalent secure
  storage plugin); no plaintext tokens in local files.

## How it will use Carender later

When Carender exposes a Django API, the Windows desktop app will call it over HTTPS for gallery
browsing, profiles, projects, posts, uploads, downloads and marketplace flows. The API/auth
boundary decision is still pending; desktop clients will most likely use a token-based flow with
credentials stored in Windows Credential Manager rather than in code. Media, paid content and 3D
files will be fetched only through authenticated Carender endpoints so the backend keeps
enforcing visibility and purchase rules.

## Files

- `pubspec.yaml` - placeholder Flutter package metadata.
- `lib/main.dart` - static Carender placeholder screen; makes no network calls.
