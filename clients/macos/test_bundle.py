"""bundle.sh and helper contracts with disposable tool stand-ins.

NOT macOS execution evidence: uv, Swift, codesign and the interpreter are
stand-ins here. smoke-bundle.sh and bundle-proof.sh on macOS are the evidence.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
SYNC = ("sync --frozen --no-dev --no-editable --refresh-package hagig "
        "--extra qwen3-asr --extra mlx-whisper")


class BundleContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hagig bundle contracts ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.mac = self.root / "clients/macos"
        self.mac.mkdir(parents=True)
        # The checkout's backend source, which the stand-in uv installs unchanged,
        # with what a wheel build leaves out lying beside it.
        source = self.root / "backend/src"
        (source / "hagig/__pycache__").mkdir(parents=True)
        (source / "launcher").mkdir()
        (source / "hagig/__init__.py").write_text("pkg")
        (source / "hagig/_native.cpython-312-darwin.so").write_text("MACHO ext")
        (source / "launcher/seatbelt-v1.sb").write_text("(version 1)")
        for ignored in ("__pycache__/stale.pyc", ".DS_Store", ".__init__.py.swp", "editor.swp", "old.pyc"):
            (source / "hagig" / ignored).write_text("ignored")
        (self.root / "LICENSE").write_text("MIT License (stand-in)\n")
        for name in ("bundle.sh", "Info.plist", "smoke-bundle.sh", "Resources/Hagig.icns"):
            (self.mac / name).parent.mkdir(exist_ok=True)
            shutil.copy2(SOURCE / name, self.mac / name)
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.log = self.root / "calls"
        self.managed = self.root / "uv python"
        self.base = self.managed / "cpython-3.12.14-macos-aarch64-none"
        self.make_managed_python()
        self.env = {
            "PATH": f"{self.tools}:/usr/bin:/bin",
            "HOME": str(self.root),
            "CALLS": str(self.log),
            "MANAGED": str(self.managed),
            # A caller's preference never reaches the bundled sync.
            "UV_PYTHON_PREFERENCE": "system",
        }
        self.stub("uname", 'if [ "$1" = -m ]; then echo arm64; else echo Darwin; fi')
        self.stub("xcodebuild", 'printf "Xcode %s\\nBuild version 1\\n" "${XCODE:-16.4}"')
        self.stub("swift", """
case "$*" in
  *--show-bin-path*) printf '%s\\n' "$PWD/.build/release" ;;
  *) mkdir -p .build/release; printf 'MACHO shell' > .build/release/HagigShell ;;
esac""")
        # A uv environment: packages in a venv whose python links to the managed one.
        self.stub("uv", """
case "$1" in
  python) [ "$2" = dir ] && printf '%s\\n' "${UV_DIR:-$MANAGED}" ;;
  sync)
    printf 'preference=%s\\n' "$UV_PYTHON_PREFERENCE" >> "$CALLS"
    env=$UV_PROJECT_ENVIRONMENT
    site=$env/lib/python3.12/site-packages
    mkdir -p "$env/bin" "$site/hagig" "$site/hagig-0.1.0.dist-info" "$site/__pycache__"
    ln -s "$MANAGED/cpython-3.12.14-macos-aarch64-none/bin/python3.12" "$env/bin/python"
    printf 'pkg' > "$site/hagig/__init__.py"
    [ -n "$NO_PROFILE" ] || printf '(version 1)' > "$site/hagig/seatbelt-v1.sb"
    printf 'MACHO ext' > "$site/hagig/_native.cpython-312-darwin.so"
    printf '{"url":"file://checkout"}' > "$site/hagig-0.1.0.dist-info/direct_url.json"
    printf 'meta' > "$site/hagig-0.1.0.dist-info/METADATA"
    printf 'import _virtualenv' > "$site/_virtualenv.pth"
    printf 'import _distutils_hack' > "$site/distutils-precedence.pth"
    printf 'shim' > "$site/_virtualenv.py"
    printf 'pyc' > "$site/__pycache__/_virtualenv.cpython-312.pyc"
    [ -z "$EXTRA_PTH" ] || printf '/somewhere\\n' > "$site/extra.pth"
    [ -z "$SITECUSTOMIZE" ] || printf 'import os' > "$site/sitecustomize.py" ;;
esac""")
        self.stub("file", 'if grep -q MACHO "${!#}"; then echo "Mach-O 64-bit arm64"; else echo "ASCII text"; fi')
        self.stub("codesign", ":")
        # Build-host search paths stand in for scipy's; only extensions carry them.
        self.stub("otool", """
case "${!#}" in
  *_native*) printf '          cmd LC_RPATH\\n         path /opt/homebrew/lib (offset 12)\\n'
             printf '          cmd LC_RPATH\\n         path @loader_path/../.dylibs (offset 12)\\n'
             printf '          cmd LC_RPATH\\n         path /usr/lib (offset 12)\\n' ;;
esac""")
        for name in ("plutil", "install_name_tool", "open"):
            self.stub(name, ":")

    def make_managed_python(self):
        base = self.base
        for directory in ("bin", "include/python3.12", "share/man", "lib/pkgconfig",
                          "lib/python3.12/site-packages/pip", "lib/python3.12/ensurepip",
                          "lib/python3.12/idlelib", "lib/python3.12/tkinter",
                          "lib/python3.12/config-3.12-darwin", "lib/python3.12/lib-dynload",
                          "lib/tcl9.0", "lib/tk9.0"):
            (base / directory).mkdir(parents=True)
        python = base / "bin/python3.12"
        python.write_text("""#!/bin/bash
# MACHO stand-in interpreter
here=$(dirname "$(dirname "$(readlink -f "$0")")")
printf '%s\\n' "python $0 $*" >> "$CALLS"
case "$*" in
  *version_info*) echo 3.12 ;;
  *base_prefix*) printf '%s\\n' "$here" ;;
  *compileall*) : ;;
  *THIRD-PARTY-NOTICES*) printf 'notices' > "$3" ;;
  *SEATBELT_PROFILE*) [ -f "$here/lib/python3.12/site-packages/hagig/seatbelt-v1.sb" ] ;;
esac
""")
        python.chmod(0o755)
        (base / "bin/python3").symlink_to("python3.12")
        (base / "bin/pip").write_text("#!/build/host/python\n")
        (base / "bin/pip").chmod(0o755)
        for name, text in (("lib/libpython3.12.dylib", "MACHO lib"),
                           ("lib/libtcl9.0.dylib", "MACHO tcl"),
                           ("lib/python3.12/lib-dynload/_ssl.cpython-312-darwin.so", "MACHO ssl"),
                           ("lib/python3.12/lib-dynload/_tkinter.cpython-312-darwin.so", "MACHO tk"),
                           ("lib/python3.12/os.py", "stdlib"),
                           ("include/python3.12/Python.h", "header")):
            (base / name).write_text(text)

    def stub(self, name, body):
        path = self.tools / name
        path.write_text(f'#!/bin/bash\nprintf "%s\\n" "{name} $*" >> "$CALLS"\n{body}\n')
        path.chmod(0o755)

    def run_bundle(self, *args):
        args = args or ("build",)
        return subprocess.run(["/bin/bash", str(self.mac / "bundle.sh"), *args],
                              cwd=self.root, env=self.env, capture_output=True, text=True)

    def calls(self):
        return self.log.read_text() if self.log.exists() else ""

    def output(self):
        return self.mac / ".build/Hagig.app"

    def assert_no_output(self):
        self.assertFalse(self.output().exists())
        self.assertFalse((self.mac / ".build/bundle.lock").exists())
        self.assertEqual(list((self.mac / ".build").glob("bundle.*")), [])
        self.assertNotIn("open ", self.calls())

    def test_usage_rejects_extra_or_unknown_arguments_without_tools(self):
        for args in (("wat",), ("build", "/prepared/Contents"), ("run", "extra")):
            with self.subTest(args=args):
                self.assertEqual(self.run_bundle(*args).returncode, 2)
        self.assertEqual(self.run_bundle("--help").returncode, 0)
        self.assertEqual(self.calls(), "")

    def test_only_the_verified_xcode_versions_build(self):
        for version, code in (("16.4", 0), ("27.2", 0), ("27.3", 1), ("16.4.1", 1), ("26.3", 1)):
            with self.subTest(version=version):
                shutil.rmtree(self.mac / ".build", ignore_errors=True)
                self.log.unlink(missing_ok=True)
                result = subprocess.run(["/bin/bash", str(self.mac / "bundle.sh"), "build"],
                                        cwd=self.root, env={**self.env, "XCODE": version},
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, code, result.stderr)
                if code:
                    self.assertIn("Select Xcode 16.4 or 27.2", result.stderr)
                    self.assertNotIn("swift ", self.calls())
                    self.assertFalse(self.output().exists())

    def test_layout_is_the_managed_interpreter_with_the_locked_packages(self):
        result = self.run_bundle()
        self.assertEqual(result.returncode, 0, result.stderr)
        contents = self.output() / "Contents"
        files = sorted(str(p.relative_to(contents)) for p in contents.rglob("*")
                       if p.is_file() or p.is_symlink())
        site = "Resources/python/lib/python3.12/site-packages"
        self.assertEqual(files, sorted([
            "Info.plist", "MacOS/HagigShell", "Helpers/hagig", "Resources/LICENSE",
            "Resources/Hagig.icns", "Resources/THIRD-PARTY-NOTICES.txt",
            "Resources/python/bin/python3.12",
            "Resources/python/lib/libpython3.12.dylib",
            "Resources/python/lib/python3.12/os.py",
            "Resources/python/lib/python3.12/lib-dynload/_ssl.cpython-312-darwin.so",
            f"{site}/hagig/__init__.py", f"{site}/hagig/_native.cpython-312-darwin.so",
            f"{site}/hagig-0.1.0.dist-info/METADATA", f"{site}/hagig/seatbelt-v1.sb",
            f"{site}/hagig/build.json",
        ]))
        self.assertEqual((contents / "Resources/LICENSE").read_text(), "MIT License (stand-in)\n")
        self.assertIn(f"uv {SYNC}\npreference=only-managed\n", self.calls())
        # The build never edits the developer's managed interpreter.
        self.assertTrue((self.base / "bin/pip").exists())
        self.assertTrue((self.base / "lib/python3.12/site-packages/pip").is_dir())

    def test_each_build_mode_syncs_its_extras_and_records_its_engines(self):
        site = "Contents/Resources/python/lib/python3.12/site-packages"
        for mode, extras, engines in (
            (None, " --extra qwen3-asr --extra mlx-whisper",
             ["mlx-whisper", "openai-compatible", "qwen3-asr"]),
            ("local", " --extra qwen3-asr --extra mlx-whisper", ["mlx-whisper", "qwen3-asr"]),
            ("remote", "", ["openai-compatible"]),
        ):
            with self.subTest(mode=mode):
                shutil.rmtree(self.mac / ".build", ignore_errors=True)
                self.log.unlink(missing_ok=True)
                result = self.run_bundle("build", *([mode] if mode else []))
                self.assertEqual(result.returncode, 0, result.stderr)
                sync = next(line for line in self.calls().splitlines()
                            if line.startswith("uv sync"))
                self.assertEqual(sync, "uv sync --frozen --no-dev --no-editable "
                                       f"--refresh-package hagig{extras}")
                recorded = json.loads((self.output() / site / "hagig/build.json").read_text())
                self.assertEqual(recorded, {"mode": mode or "full", "engines": engines})
        self.assertEqual(self.run_bundle("build", "cloud").returncode, 2)

    def test_everything_is_signed_inside_out_after_compiling(self):
        self.assertEqual(self.run_bundle().returncode, 0)
        calls = self.calls().splitlines()
        signs = [i for i, line in enumerate(calls) if line.startswith("codesign --force")]
        compile_at = next(i for i, line in enumerate(calls) if "compileall" in line)
        self.assertEqual(len(signs), 3)
        self.assertLess(compile_at, signs[0])
        python = calls[signs[0]]
        for member in ("bin/python3.12", "lib/libpython3.12.dylib", "_ssl.cpython-312-darwin.so",
                       "_native.cpython-312-darwin.so"):
            self.assertIn(member, python)
        self.assertNotIn("libtcl", python)
        self.assertIn("Helpers/hagig", calls[signs[1]])
        self.assertIn("MacOS/HagigShell", calls[signs[1]])
        self.assertTrue(calls[signs[2]].endswith("/Hagig.app"))
        self.assertTrue(calls[signs[2] + 1].startswith("codesign --verify --deep --strict"))
        self.assertTrue(all(str(self.managed) not in calls[i] for i in signs))
        # Only the build-host search path goes, and before anything is signed.
        deletes = [i for i, line in enumerate(calls) if line.startswith("install_name_tool -delete_rpath")]
        self.assertEqual([calls[i].split()[2] for i in deletes], ["@loader_path", "/opt/homebrew/lib"])
        self.assertTrue(calls[deletes[1]].endswith("_native.cpython-312-darwin.so"))
        self.assertLess(deletes[1], signs[0])

    def test_startup_code_missing_profile_or_unmanaged_python_never_publish(self):
        # UV_DIR stands in for an interpreter outside uv's managed directory.
        for name, value in (("EXTRA_PTH", "1"), ("SITECUSTOMIZE", "1"), ("NO_PROFILE", "1"),
                            ("UV_DIR", "/usr")):
            with self.subTest(variable=name):
                self.env[name] = value
                self.assertNotEqual(self.run_bundle("run").returncode, 0)
                self.assert_no_output()
                del self.env[name]

    def test_a_cached_backend_that_differs_from_the_checkout_never_publishes(self):
        # uv keeps a built wheel of the project until pyproject.toml changes, so
        # the installed package can be an earlier state of the checkout.
        source = self.root / "backend/src"
        edits = (("hagig/__init__.py", "edited since uv cached its wheel"),  # stale content
                 ("hagig/added.py", "new module"),                           # missing from the wheel
                 ("hagig/_native.cpython-312-darwin.so", None),              # deleted, still in the wheel
                 ("launcher/seatbelt-v1.sb", "(version 1) edited"))          # stale force-included profile
        for name, text in edits:
            with self.subTest(file=name):
                path = source / name
                original = path.read_text() if path.exists() else None
                path.write_text(text) if text is not None else path.unlink()
                result = self.run_bundle("run")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("differ at hagig/", result.stderr)
                self.assert_no_output()
                path.write_text(original) if original is not None else path.unlink()
        self.assertEqual(self.run_bundle().returncode, 0)
        shutil.rmtree(self.output())

        # An enumeration that fails part-way is a refusal, not a shorter comparison.
        self.stub("find", """
case "$*" in
  *backend/src/hagig*) exit 1 ;;
  *) exec /usr/bin/find "$@" ;;
esac""")
        result = self.run_bundle("run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Could not list the backend files", result.stderr)
        self.assert_no_output()
        (self.tools / "find").unlink()

        shutil.rmtree(source / "hagig")
        self.assertNotEqual(self.run_bundle("run").returncode, 0)
        self.assert_no_output()

    def test_failure_cleans_staging_and_does_not_publish_or_launch(self):
        for tool in ("swift", "uv", "install_name_tool", "codesign"):
            with self.subTest(tool=tool):
                original = (self.tools / tool).read_text()
                self.stub(tool, "exit 19")
                self.assertNotEqual(self.run_bundle("run").returncode, 0)
                self.assert_no_output()
                (self.tools / tool).write_text(original)

    def test_existing_bundle_symlink_lock_or_non_macos_is_refused(self):
        build = self.mac / ".build"
        build.mkdir()
        bundle = build / "Hagig.app"
        bundle.mkdir()
        (bundle / "keep").write_text("live paired bytes")
        self.assertNotEqual(self.run_bundle().returncode, 0)
        self.assertEqual((bundle / "keep").read_text(), "live paired bytes")
        shutil.rmtree(bundle)
        bundle.symlink_to(self.root / "missing")
        self.assertNotEqual(self.run_bundle("run").returncode, 0)
        self.assertTrue(bundle.is_symlink())
        bundle.unlink()
        (build / "bundle.lock").mkdir()
        self.assertNotEqual(self.run_bundle().returncode, 0)
        self.assertTrue((build / "bundle.lock").is_dir())
        (build / "bundle.lock").rmdir()
        self.stub("uname", "echo Linux")
        self.assertNotEqual(self.run_bundle().returncode, 0)
        self.assertNotIn("uv sync", self.calls())
        self.assertNotIn("open ", self.calls())

    def test_symlink_build_directory_refused(self):
        (self.mac / ".build").symlink_to(self.root, target_is_directory=True)
        self.assertNotEqual(self.run_bundle().returncode, 0)
        self.assertFalse((self.root / "Hagig.app").exists())

    def test_run_opens_the_bundle_only_after_success(self):
        result = self.run_bundle("run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"open {self.output()}\n", self.calls())

    def test_release_version_is_stamped_before_signing_and_malformed_ones_refused(self):
        for bad in ("v0.2.0", "0.2", "0.2.0-beta", "01.2.0", "1.2.3.4", "0.2.0\n"):
            with self.subTest(version=bad):
                self.env["HAGIG_VERSION"] = bad
                result = self.run_bundle()
                self.assertEqual(result.returncode, 2)
                self.assertIn("HAGIG_VERSION", result.stderr)
                self.assertEqual(self.calls(), "")
        self.env["HAGIG_VERSION"] = "10.0.3"
        self.assertEqual(self.run_bundle().returncode, 0)
        calls = self.calls().splitlines()
        stamps = [i for i, line in enumerate(calls) if line.startswith("plutil -replace")]
        self.assertEqual([calls[i].split()[2:5] for i in stamps],
                         [["CFBundleShortVersionString", "-string", "10.0.3"],
                          ["CFBundleVersion", "-string", "10.0.3"]])
        self.assertTrue(all(calls[i].endswith("/Hagig.app/Contents/Info.plist") for i in stamps))
        first_sign = next(i for i, line in enumerate(calls) if line.startswith("codesign --force"))
        self.assertLess(stamps[-1], first_sign)
        # Without a release version the committed Info.plist is used as it is.
        del self.env["HAGIG_VERSION"]
        shutil.rmtree(self.output())
        self.log.unlink()
        self.assertEqual(self.run_bundle().returncode, 0)
        self.assertNotIn("plutil -replace", self.calls())

    def test_helper_execs_the_bundled_interpreter_relative_to_itself(self):
        self.assertEqual(self.run_bundle().returncode, 0)
        app = self.root / "moved elsewhere/Hagig.app"
        app.parent.mkdir()
        shutil.move(str(self.output()), app)
        record = self.root / "record.json"
        interpreter = app / "Contents/Resources/python/bin/python3.12"
        interpreter.write_text(f"""#!{sys.executable} -I
import json, os, sys
json.dump({{"argv": sys.argv, "env": dict(os.environ)}}, open({str(record)!r}, "w"))
sys.exit(int(open({str(self.root / "exit")!r}).read()))
""")
        (self.root / "exit").write_text("2")
        link = self.root / "via link"
        link.symlink_to(app.parent, target_is_directory=True)
        helpers = app / "Contents/Helpers"
        # Homebrew's `binary` link to the helper, and a relative link to that link.
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        (bin_dir / "hagig").symlink_to(helpers / "hagig")
        (bin_dir / "hagig-again").symlink_to("hagig")
        for program, cwd in ((str(helpers / "hagig"), "/"), ("./hagig", helpers),
                             ("../../Contents/Helpers/hagig", helpers),
                             (str(link / "Hagig.app/Contents/Helpers/hagig"), "/"),
                             (str(bin_dir / "hagig"), "/"), (str(bin_dir / "hagig-again"), "/"),
                             ("./hagig", bin_dir)):
            with self.subTest(program=program):
                record.unlink(missing_ok=True)
                # No PATH, uv, PYTHONPATH or developer variables at all.
                done = subprocess.run([program, "start", "--x y"], cwd=cwd, env={},
                                      capture_output=True)
                self.assertEqual(done.returncode, 2, done.stderr)
                seen = json.loads(record.read_text())
                self.assertEqual(seen["argv"][0], str(interpreter))
                self.assertEqual(seen["argv"][1:4], ["-I", "-B", "-c"])
                self.assertIn("from hagig.cli import app", seen["argv"][4])
                self.assertEqual(seen["argv"][5:], ["start", "--x y"])
                self.assertEqual(seen["env"]["UV_OFFLINE"], "1")
                self.assertEqual(seen["env"]["UV_PYTHON_DOWNLOADS"], "never")
                self.assertNotIn("PYTHONPATH", seen["env"])
                self.assertFalse(any(str(self.root / "clients") in value
                                     for value in seen["env"].values()))

    def test_smoke_refuses_a_bundle_inside_the_checkout_or_a_relative_path(self):
        self.assertEqual(self.run_bundle().returncode, 0)
        self.log.unlink()
        for target in (str(self.output()), "clients/macos/.build/Hagig.app"):
            with self.subTest(target=target):
                done = subprocess.run(["/bin/bash", str(self.mac / "smoke-bundle.sh"), target],
                                      cwd=self.root, env=self.env, capture_output=True, text=True)
                self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("codesign", self.calls())


class DmgContracts(unittest.TestCase):
    """package-dmg.sh with stand-in hdiutil, plutil and codesign (not native evidence)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hagig dmg contracts ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.app = self.root / "built apps/Hagig.app"
        site = self.app / "Contents/Resources/python/lib/python3.12/site-packages/hagig"
        site.mkdir(parents=True)
        (self.app / "Contents/Info.plist").write_text("plist")
        self.build_json = site / "build.json"
        self.out = self.root / "release out"
        self.env = {"PATH": f"{self.tools}:/usr/bin:/bin", "APP_VERSION": "0.3.1"}
        self.stub("uname", "echo Darwin")
        self.stub("plutil", """
case "$2" in
  CFBundleShortVersionString) printf '%s\\n' "$APP_VERSION" ;;
  mode) python3 -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["mode"])' "${!#}" ;;
esac""")
        self.stub("codesign", 'exit "${CODESIGN_EXIT:-0}"')
        self.stub("ditto", 'cp -R "$1" "$2"')
        # The image's bytes depend on what went into it, so the checksum is real.
        self.stub("hdiutil", """
while [ "$#" -gt 1 ]; do
  [ "$1" != -srcfolder ] || src=$2
  shift
done
find "$src" | LC_ALL=C sort | sed "s|^$src||" > "$1"
""")
        self.stub("shasum", """python3 -I -c 'import hashlib, sys
print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest(), sys.argv[1])' "$3\"""")

    def stub(self, name, body):
        path = self.tools / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def package(self, mode="full", *args):
        self.build_json.write_text(json.dumps({"mode": mode, "engines": []}))
        args = args or (str(self.app), str(self.out))
        return subprocess.run(["/bin/bash", str(SOURCE / "package-dmg.sh"), *args],
                              env=self.env, capture_output=True, text=True)

    def test_dmg_and_checksum_for_each_build_mode_and_no_cask(self):
        for mode, prefix in (("full", "Hagig"), ("remote", "Hagig-Remote"), ("local", "Hagig-Local")):
            with self.subTest(mode=mode):
                result = self.package(mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                dmg = self.out / f"{prefix}-0.3.1-arm64.dmg"
                digest = hashlib.sha256(dmg.read_bytes()).hexdigest()
                # The image holds the app and an Applications link, nothing else.
                listed = dmg.read_text().split()
                self.assertEqual({line.split("/")[1] for line in listed}, {"Applications", "Hagig.app"})
                self.assertIn("/Hagig.app/Contents/Info.plist", listed)
                self.assertEqual((self.out / f"{dmg.name}.sha256").read_text(),
                                 f"{digest}  {dmg.name}\n")
                # Publishing is the DMG and its checksum only; casks come from write-cask.sh.
                self.assertEqual(sorted(p.name for p in self.out.iterdir()),
                                 sorted([dmg.name, f"{dmg.name}.sha256"]))
                shutil.rmtree(self.out)

    def test_existing_output_unverified_app_or_bad_input_writes_nothing(self):
        self.out.mkdir()
        earlier = self.out / "Hagig-0.3.1-arm64.dmg.sha256"
        earlier.write_text("earlier checksum")
        self.assertNotEqual(self.package().returncode, 0)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [earlier.name])
        self.assertEqual(earlier.read_text(), "earlier checksum")
        shutil.rmtree(self.out)
        for change, value in (("CODESIGN_EXIT", "1"), ("APP_VERSION", "0.3")):
            with self.subTest(change=change):
                self.env[change] = value
                self.assertNotEqual(self.package().returncode, 0)
                self.assertFalse(self.out.exists() and any(self.out.iterdir()))
                self.env.pop(change)
                self.env["APP_VERSION"] = "0.3.1"
        self.assertNotEqual(self.package("cloud").returncode, 0)
        for args in (("Hagig.app", str(self.out)), (str(self.app), "release"), (str(self.app),)):
            with self.subTest(args=args):
                self.assertEqual(self.package("full", *args).returncode, 2)
        self.stub("uname", "echo Linux")
        self.assertNotEqual(self.package().returncode, 0)
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))


class CaskContracts(unittest.TestCase):
    """write-cask.sh against a stand-in published release served over file://."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hagig cask contracts ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.releases = self.root / "releases"
        self.tap = self.root / "homebrew tap"
        (self.tap / ".git").mkdir(parents=True)
        self.env = {"PATH": "/usr/bin:/bin", "HAGIG_RELEASE_BASE": self.releases.as_uri()}

    def publish(self, version, name, data, listed_digest=None):
        folder = self.releases / f"v{version}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        digest = listed_digest or hashlib.sha256(data).hexdigest()
        (folder / f"{name}.sha256").write_text(f"{digest}  {name}\n")
        return digest

    def write(self, *args):
        return subprocess.run(["/bin/bash", str(SOURCE / "write-cask.sh"), *args],
                              env=self.env, capture_output=True, text=True)

    def test_cask_carries_the_published_checksum_for_each_mode(self):
        for mode, token, prefix, conflicts in (
            ("full", "hagig", "Hagig", ("hagig-local", "hagig-remote")),
            ("remote", "hagig-remote", "Hagig-Remote", ("hagig", "hagig-local")),
            ("local", "hagig-local", "Hagig-Local", ("hagig", "hagig-remote")),
        ):
            with self.subTest(mode=mode):
                name = f"{prefix}-0.3.1-arm64.dmg"
                digest = self.publish("0.3.1", name, f"image {mode}".encode())
                result = self.write("0.3.1", mode, str(self.tap))
                self.assertEqual(result.returncode, 0, result.stderr)
                cask = (self.tap / "Casks" / f"{token}.rb").read_text()
                self.assertTrue(cask.startswith(f'cask "{token}" do\n'))
                self.assertIn('  version "0.3.1"\n', cask)
                self.assertIn(f'  sha256 "{digest}"\n', cask)
                url = re.search(r'^  url "([^"]+)"$', cask, re.M).group(1)
                self.assertEqual(url.replace("#{version}", "0.3.1"),
                                 f"https://github.com/mattjmcnaughton/hagig/releases/download/v0.3.1/{name}")
                self.assertIn("  conflicts_with cask: [\n"
                              + "".join(f'    "{c}",\n' for c in conflicts) + "  ]\n", cask)
                # --zap removes every provider's Keychain key and the runtime folder.
                for provider in ("openai", "openrouter", "custom"):
                    self.assertIn(provider, cask[cask.index("zap script:"):])
                self.assertIn("delete-generic-password -s com.mattjmcnaughton.hagig.api-key", cask)
                self.assertIn("DARWIN_USER_TEMP_DIR)hagig", cask)
                self.assertIn('  binary "#{appdir}/Hagig.app/Contents/Helpers/hagig"\n', cask)
                self.assertNotIn("@", cask)

    def test_updating_replaces_the_previous_version(self):
        self.publish("0.3.1", "Hagig-0.3.1-arm64.dmg", b"old")
        new = self.publish("0.3.2", "Hagig-0.3.2-arm64.dmg", b"new")
        self.assertEqual(self.write("0.3.1", "full", str(self.tap)).returncode, 0)
        self.assertEqual(self.write("0.3.2", "full", str(self.tap)).returncode, 0)
        cask = (self.tap / "Casks/hagig.rb").read_text()
        self.assertIn('  version "0.3.2"\n', cask)
        self.assertIn(f'  sha256 "{new}"\n', cask)

    def test_unpublished_mismatched_or_bad_input_writes_nothing(self):
        cask = self.tap / "Casks/hagig.rb"
        # No release for this version yet.
        self.assertNotEqual(self.write("0.3.1", "full", str(self.tap)).returncode, 0)
        self.assertFalse(cask.exists())
        # A DMG that does not match its published checksum.
        self.publish("0.3.1", "Hagig-0.3.1-arm64.dmg", b"tampered", listed_digest="a" * 64)
        result = self.write("0.3.1", "full", str(self.tap))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match", result.stderr)
        self.assertFalse(cask.exists())
        for args in (("v0.3.1", "full", str(self.tap)), ("0.3.1", "cloud", str(self.tap)),
                     ("0.3.1", "full", "homebrew-tap"), ("0.3.1", "full")):
            with self.subTest(args=args):
                self.assertEqual(self.write(*args).returncode, 2)
        shutil.rmtree(self.tap / ".git")
        self.publish("0.3.2", "Hagig-0.3.2-arm64.dmg", b"fine")
        self.assertNotEqual(self.write("0.3.2", "full", str(self.tap)).returncode, 0)
        self.assertFalse(cask.exists())


if __name__ == "__main__":
    unittest.main()
