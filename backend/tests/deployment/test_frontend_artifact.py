import shutil
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings


class FrontendArtifactTests(SimpleTestCase):
    """Verify production SPA artifact checks fail closed."""

    def setUp(self):
        """Create an isolated representative Vite artifact."""

        self.directory = Path(tempfile.mkdtemp())
        self.assets = self.directory / "assets"
        self.static_root = self.directory / "static"
        self.assets.mkdir()
        (self.static_root / "assets").mkdir(parents=True)
        self.override = override_settings(
            FRONTEND_DIST_DIR=self.directory,
            FRONTEND_ASSETS_DIR=self.assets,
            STATIC_ROOT=self.static_root,
            ALLOWED_HOSTS=["testserver"],
            SECURE_SSL_REDIRECT=False,
        )
        self.override.enable()
        self.dashboard_template = self.directory / "certification-dashboard.template.html"
        self.dashboard_template.write_text("__AW_DASHBOARD_SNAPSHOT_V1__", encoding="utf-8")
        self.write_pwa_artifact()

    def tearDown(self):
        """Remove isolated frontend files and settings."""

        self.override.disable()
        shutil.rmtree(self.directory, ignore_errors=True)

    def test_valid_artifact_is_served_for_nested_spa_route(self):
        """The command accepts matching HTML, assets, and Django fallback."""

        self.write_valid_artifact()

        call_command("verify_frontend_artifact", verbosity=0)

    def test_serves_favicon_and_apple_touch_icon(self):
        """The browser and iOS icons are served from the app's artifact."""

        for name, media_type, body in (
            ("favicon.ico", "image/vnd.microsoft.icon", b"ico"),
            ("apple-touch-icon.png", "image/png", b"png"),
        ):
            with self.subTest(name=name):
                response = self.client.get(f"/app/icons/{name}", secure=True)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Content-Type"], media_type)
                self.assertEqual(response.headers["Cache-Control"], "no-cache")
                self.assertEqual(b"".join(response.streaming_content), body)

    def test_collectstatic_copies_only_explicit_frontend_assets(self):
        """The collectstatic source cannot include its surrounding Python package."""

        package_root = self.directory / "server-package"
        package_assets = package_root / "assets"
        package_assets.mkdir(parents=True)
        (package_root / "views.py").write_text("SECRET = 'server-only'", encoding="utf-8")
        (package_assets / "app.js").write_text("export{}", encoding="utf-8")
        (package_assets / "app.css").write_text("body{}", encoding="utf-8")
        self.write_index("/core/assets/app.js")
        with override_settings(
            FRONTEND_ASSETS_DIR=package_assets,
            STATICFILES_DIRS=[("assets", package_assets)],
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                },
                "staticfiles": {
                    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
                },
            },
        ):
            call_command("collectstatic", interactive=False, verbosity=0)
            call_command("verify_frontend_artifact", verbosity=0)

        self.assertFalse((self.static_root / "views.py").exists())

    def test_verify_rejects_python_package_static_source(self):
        """A package root cannot silently become a public static directory."""

        self.write_valid_artifact()
        package_root = self.directory / "server-package"
        package_root.mkdir()
        (package_root / "views.py").write_text("SECRET = 'server-only'", encoding="utf-8")

        with override_settings(STATICFILES_DIRS=[package_root]):
            with self.assertRaisesMessage(CommandError, "exposes server-side source"):
                call_command("verify_frontend_artifact", verbosity=0)

    def test_verify_rejects_stale_collected_python_source(self):
        """Old package files remain deployment-blocking until static output is cleared."""

        self.write_valid_artifact()
        (self.static_root / "urls.py").write_text("urlpatterns = []", encoding="utf-8")

        with self.assertRaisesMessage(CommandError, "Collected static output"):
            call_command("verify_frontend_artifact", verbosity=0)

    def test_missing_referenced_asset_blocks_deployment(self):
        """A stale index cannot point at a missing immutable asset."""

        self.write_valid_artifact()
        (self.assets / "app.js").unlink()

        with self.assertRaisesMessage(CommandError, "missing or empty"):
            call_command("verify_frontend_artifact", verbosity=0)

    def test_dashboard_template_is_required_for_deployment(self):
        from awcenter.frontend_artifact import frontend_files_are_ready

        self.write_valid_artifact()
        self.dashboard_template.unlink()
        self.assertFalse(frontend_files_are_ready())
        with self.assertRaisesMessage(CommandError, "Dashboard HTML template"):
            call_command("verify_frontend_artifact", verbosity=0)
        self.dashboard_template.write_text("obsolete", encoding="utf-8")
        with self.assertRaisesMessage(CommandError, "incompatible"):
            call_command("verify_frontend_artifact", verbosity=0)

    def test_missing_pwa_artifact_blocks_deployment(self):
        """A partial PWA cannot pass the immutable frontend release gate."""

        self.write_valid_artifact()
        (self.directory / "app" / "sw.js").unlink()

        with self.assertRaisesMessage(CommandError, "PWA artifact is missing or empty"):
            call_command("verify_frontend_artifact", verbosity=0)

    def test_unsafe_asset_path_blocks_deployment(self):
        """A shell cannot escape the configured immutable asset directory."""

        (self.directory / "outside.js").write_text("unsafe", encoding="utf-8")
        self.write_index("/core/assets/../outside.js")
        (self.assets / "app.css").write_text("body{}", encoding="utf-8")
        (self.static_root / "assets" / "app.css").write_text("body{}", encoding="utf-8")

        with self.assertRaisesMessage(CommandError, "unsafe asset path"):
            call_command("verify_frontend_artifact", verbosity=0)

    def test_missing_collected_asset_blocks_deployment(self):
        """A valid dist file is insufficient when collectstatic output is stale."""

        self.write_valid_artifact()
        (self.static_root / "assets" / "app.js").unlink()

        with self.assertRaisesMessage(CommandError, "Collected frontend asset"):
            call_command("verify_frontend_artifact", verbosity=0)

    def test_manager_detects_missing_build_separately_from_pending_collectstatic(self):
        from awcenter.frontend_artifact import frontend_files_are_ready

        self.write_source_artifact()
        self.assertFalse(frontend_files_are_ready())
        self.assertTrue(frontend_files_are_ready(require_collected=False))
        (self.assets / "app.js").unlink()
        self.assertFalse(frontend_files_are_ready(require_collected=False))

    def test_shell_requires_both_javascript_and_css(self):
        """An incomplete build cannot pass with only one entry asset type."""

        (self.assets / "app.js").write_text("export{}", encoding="utf-8")
        self.write_index("/core/assets/app.js", stylesheet="")

        with self.assertRaisesMessage(CommandError, "JavaScript and CSS"):
            call_command("verify_frontend_artifact", verbosity=0)

    def write_valid_artifact(self):
        """Write a minimal non-empty Vite-style shell and assets."""

        self.write_source_artifact()
        (self.static_root / "assets" / "app.js").write_text("export{}", encoding="utf-8")
        (self.static_root / "assets" / "app.css").write_text("body{}", encoding="utf-8")

    def write_source_artifact(self):
        """Write the source side of a minimal Vite artifact."""

        (self.assets / "app.js").write_text("export{}", encoding="utf-8")
        (self.assets / "app.css").write_text("body{}", encoding="utf-8")
        self.write_index("/core/assets/app.js")
        self.write_pwa_artifact()

    def write_pwa_artifact(self):
        """Write the fixed-name files required by the production PWA routes."""

        pwa_root = self.directory / "app"
        icon_root = pwa_root / "icons"
        icon_root.mkdir(parents=True, exist_ok=True)
        (pwa_root / "manifest.webmanifest").write_text("{}", encoding="utf-8")
        (pwa_root / "sw.js").write_text("self.addEventListener('fetch', () => {})", encoding="utf-8")
        for name in ("pwa-192.png", "pwa-512.png", "pwa-maskable-512.png", "apple-touch-icon.png"):
            (icon_root / name).write_bytes(b"png")
        (icon_root / "favicon.ico").write_bytes(b"ico")

    def write_index(self, script, stylesheet="/core/assets/app.css"):
        """Write a bounded SPA shell with configurable asset references."""

        link = f'<link rel="stylesheet" href="{stylesheet}">' if stylesheet else ""
        html = f'<!doctype html><html><head>{link}</head><body><script src="{script}"></script></body></html>'
        (self.directory / "index.html").write_text(html, encoding="utf-8")
