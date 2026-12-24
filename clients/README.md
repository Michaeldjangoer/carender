# Carender client skeletons

This folder holds **minimal, non-runnable placeholders** for the future Carender apps. They exist
only to reserve the project layout and document the intended stack; there is no API client,
authentication, upload flow, marketplace code or 3D viewer here yet.

| Folder | Future platform | Intended stack | Status |
| --- | --- | --- | --- |
| [`android/`](android/) | Android phones/tablets | Flutter (Dart) | Skeleton only |
| [`ios/`](ios/) | iPhone/iPad | Flutter (Dart) | Skeleton only |
| [`windows/`](windows/) | Windows desktop | Flutter (Dart) desktop | Skeleton only |
| [`macos/`](macos/) | macOS desktop | Flutter (Dart) desktop | Skeleton only |

Each platform folder contains:

- `README.md` - platform notes, future stack and API/auth plan.
- `pubspec.yaml` - Flutter package metadata placeholder.
- `lib/main.dart` - a static placeholder screen with no network calls.

## Why Flutter for every platform

Caromputer already uses Flutter/Dart skeletons for its client folders, so Carender follows the
same convention. One Dart codebase can later target Android, iOS, Windows and macOS while still
allowing platform-specific plugins where needed. These folders are **not** wired into the Django
app and the web app does not depend on them.

## Future Carender API and auth boundary

The Django project in the repository root remains the source of truth. When client work begins,
Carender will expose a versioned JSON API (for example `/api/v1/...`) for gallery browsing,
profiles, projects, posts, uploads, downloads and marketplace purchases. That API does not exist
yet and the exact shape is intentionally undecided.

- **Auth:** the API/auth boundary still needs a decision. Mobile and desktop clients will most
  likely use a token-based flow (for example Django REST Framework token or JWT) rather than
  browser session cookies; if session auth is chosen instead, CSRF handling must be designed for
  clients. The final choice is a product/security decision, not part of this skeleton.
- **Credential storage:** when auth is added, tokens or session identifiers must live in each
  platform's secure storage (Android Keystore, iOS Keychain, Windows Credential Manager, macOS
  Keychain), never in source files or `pubspec.yaml`.
- **Media and visibility:** uploads, paid content and 3D files will go through authenticated API
  endpoints that reuse Carender's existing server-side permission and visibility rules. The
  clients must not bypass those rules.
- **Configuration:** the future base URL (for example the Carender Render hostname) will be
  injected at build time per environment; no production secrets belong in any client repository.

## Ground rules for future client work

- English-first user-facing text.
- No CDN-hosted fonts or framework scripts required for core screens.
- Keep Carender's visual identity (dark default with a light option) and accessible controls.
- Add real API calls only after the API/auth boundary is agreed, with tests for each client.
