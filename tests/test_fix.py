#!/usr/bin/env python3
"""Unit and contract tests for luci-app-zwrt-fix v1.0.0."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
UCODE = shutil.which("ucode")
UCODE_LIB = os.environ.get("UCODE_LIB", "")


def write_lf(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    return path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_env(tmp: Path) -> tuple[Path, Path, dict[str, str]]:
    sr = tmp / "sysroot"
    bin_dir = tmp / "bin"
    sr.mkdir(parents=True, exist_ok=True)
    bin_dir.mkdir(parents=True, exist_ok=True)
    (sr / "etc/config").mkdir(parents=True, exist_ok=True)
    (sr / "etc/zwrt-fix").mkdir(parents=True, exist_ok=True)
    (sr / "tmp/sysinfo").mkdir(parents=True, exist_ok=True)
    (sr / "usr/sbin").mkdir(parents=True, exist_ok=True)
    (sr / "www/luci-static/resources").mkdir(parents=True, exist_ok=True)

    write_lf(sr / "etc/ap3000m-build.tag", "AP3000M-immortalwrt-master-20261222-repack-abc\n")
    write_lf(sr / "tmp/sysinfo/board_name", "airpi,ap3000m\n")
    write_lf(
        sr / "etc/config/zwrt_fix",
        "config main 'main'\n"
        "\toption repo 'AA9skillz-BN/OpenWRT-CI'\n"
        "\toption branch 'main'\n"
        "\toption use_mirror '1'\n"
        "\toption auto_check '1'\n",
    )

    env = os.environ.copy()
    env["ZWRT_FIX_ROOT"] = str(sr)
    env["ZWRT_FIX_CACHE"] = str(sr / "tmp/zwrt-fix-cache.json")
    env["ZWRT_FIX_WATCH_INTERVAL"] = "0"
    env["ZWRT_FIX_WATCH_SYNC"] = "1"
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '/usr/bin:/bin')}"
    return sr, bin_dir, env


class ZwrtFixContractTests(unittest.TestCase):
    def test_package_contracts_and_makefile_install_harness(self):
        mk = (REPO / "Makefile").read_text(encoding="utf-8")
        self.assertIn("PKG_NAME:=luci-app-zwrt-fix", mk)
        self.assertIn("PKG_VERSION:=1.2.0", mk)
        self.assertIn("PKGARCH:=all", mk)
        self.assertNotIn("$$f", mk)

        keep = (REPO / "root/lib/upgrade/keep.d/luci-app-zwrt-fix").read_text(encoding="utf-8")
        keep_lines = [ln.strip() for ln in keep.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        self.assertEqual(sorted(keep_lines), ["/etc/config/zwrt_fix", "/etc/zwrt-fix/audit.jsonl"])

        menu = json.loads((REPO / "root/usr/share/luci/menu.d/luci-app-zwrt-fix.json").read_text(encoding="utf-8"))
        self.assertIn("admin/system/zwrt-fix", menu)
        self.assertEqual(menu["admin/system/zwrt-fix"]["order"], 72)

        acl = json.loads((REPO / "root/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json").read_text(encoding="utf-8"))
        self.assertIn("luci-app-zwrt-fix", acl)
        self.assertIn("luci.zwrt_fix", acl["luci-app-zwrt-fix"]["read"]["ubus"])
        self.assertIn("config_audit", acl["luci-app-zwrt-fix"]["read"]["ubus"]["luci.zwrt_fix"])
        self.assertIn("diag_bundle", acl["luci-app-zwrt-fix"]["read"]["ubus"]["luci.zwrt_fix"])
        self.assertIn("luci.zwrt_fix", acl["luci-app-zwrt-fix"]["write"]["ubus"])

        init_txt = (REPO / "root/etc/init.d/zwrt-fix").read_text(encoding="utf-8")
        self.assertIn("START=96", init_txt)

        uc = (REPO / "root/usr/share/rpcd/ucode/zwrt-fix.uc").read_text(encoding="utf-8")
        self.assertNotIn("/\\x00/", uc)
        self.assertNotIn("(?:", uc)
        self.assertIsNone(re.search(r"/[^/\n]*(?<!\\)\[[^\]\n]*\\[sdwSDW][^\]\n]*\][^/\n]*/", uc))
        self.assertIsNone(re.search(r"\.(toUpperCase|toLowerCase|startsWith|endsWith|includes)\(", uc))

        for sh_rel in ("root/usr/sbin/zwrt-fix", "root/etc/init.d/zwrt-fix", "root/etc/uci-defaults/99-zwrt-fix"):
            res = subprocess.run(["sh", "-n", str(REPO / sh_rel)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{sh_rel}: {res.stderr}")

        node = shutil.which("node")
        if node:
            res = subprocess.run(
                [node, "--check", str(REPO / "htdocs/luci-static/resources/view/zwrt-fix/overview.js")],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            inc = t / "inc"
            inc.mkdir()
            write_lf(t / "rules.mk", "")
            write_lf(
                inc / "package.mk",
                "INSTALL_DIR:=install -d -m0755\n"
                "INSTALL_BIN:=install -m0755\n"
                "INSTALL_DATA:=install -m0644\n"
                "INSTALL_CONF:=install -m0600\n"
                "BuildPackage=\n",
            )
            write_lf(
                t / "run.mk",
                f"TOPDIR:={t}\nINCLUDE_DIR:={inc}\nDEST:={t}/stage\n"
                f"include {REPO}/Makefile\n"
                "all:\n\t$(call Package/luci-app-zwrt-fix/install,$(DEST))\n",
            )
            res = subprocess.run(["make", "-f", str(t / "run.mk"), "all"], cwd=str(REPO), capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

            stage = t / "stage"
            expected = {
                "www/luci-static/resources/view/zwrt-fix/overview.js": False,
                "www/luci-static/resources/view/zwrt-fix/overview.css": False,
                "usr/sbin/zwrt-fix": True,
                "etc/init.d/zwrt-fix": True,
                "etc/uci-defaults/99-zwrt-fix": True,
                "usr/share/luci/menu.d/luci-app-zwrt-fix.json": False,
                "usr/share/rpcd/acl.d/luci-app-zwrt-fix.json": False,
                "usr/share/rpcd/ucode/zwrt-fix.uc": False,
                "etc/config/zwrt_fix": False,
                "lib/upgrade/keep.d/luci-app-zwrt-fix": False,
            }
            for rel, should_exec in expected.items():
                p = stage / rel
                self.assertTrue(p.is_file(), f"Missing installed file: {rel}")
                is_exec = bool(p.stat().st_mode & 0o111)
                self.assertEqual(is_exec, should_exec, f"Exec bit mismatch for {rel}")


class ZwrtFixEngineTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_manifest_trust_boundary_and_eligibility(self):
        sr, bin_dir, env = make_env(self.tmp)
        payload_ok = b"#!/bin/sh\necho patched\n"
        payload_sha = sha256_bytes(payload_ok)
        payload_file = self.tmp / "patch_ok.sh"
        payload_file.write_bytes(payload_ok)

        manifest = {
            "schema": 1,
            "updated_at": "2026-12-22T00:00:00Z",
            "patches": [
                {
                    "id": "fix-20261222-crit",
                    "title": "关键安全修补",
                    "summary": "修复演示脚本",
                    "severity": "critical",
                    "models": ["ap3000m"],
                    "min_build": "20261201",
                    "max_build": "20261231",
                    "reboot_required": False,
                    "reload_services": ["rpcd"],
                    "files": [
                        {
                            "src": "Patches/files/fix-20261222-crit/demo.sh",
                            "dst": "/usr/sbin/zwrt-demo-tool",
                            "mode": "0755",
                            "sha256": payload_sha,
                        }
                    ],
                },
                {
                    "id": "fix-20261222-other-model",
                    "title": "其他机型补丁",
                    "summary": "仅限 tr3000",
                    "severity": "recommended",
                    "models": ["tr3000"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [],
                },
                {
                    "id": "fix-20261222-unbounded",
                    "title": "无版本边界补丁",
                    "summary": "全版本可用",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {
                            "src": "Patches/files/fix-20261222-unbounded/demo.sh",
                            "dst": "/usr/sbin/zwrt-unbounded",
                            "mode": "0755",
                            "sha256": payload_sha,
                        }
                    ],
                },
                {
                    "id": "fix-20261222-badsha",
                    "title": "坏哈希测试",
                    "summary": "验证 SHA-256 拒绝",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {
                            "src": "Patches/files/fix-20261222-badsha/demo.sh",
                            "dst": "/usr/sbin/zwrt-badsha",
                            "mode": "0755",
                            "sha256": "0" * 64,
                        }
                    ],
                },
            ],
        }
        manifest_path = write_lf(self.tmp / "manifest.json", json.dumps(manifest))
        url_log = self.tmp / "curl_urls.log"

        mock_curl = write_lf(
            bin_dir / "curl",
            f"""#!/bin/sh
dest="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) shift; dest="$1" ;;
    http*) url="$1" ;;
  esac
  shift
done
printf '%s\\n' "$url" >> "{url_log.as_posix()}"
case "$url" in
  *raw.githubusercontent.com*/Patches/manifest.json*)
    if [ -n "$dest" ]; then cp "{manifest_path.as_posix()}" "$dest"; else cat "{manifest_path.as_posix()}"; fi
    exit 0 ;;
  *api.github.com*/contents/Patches/manifest.json*)
    # Test fallback or direct raw acceptance (Accept: raw)
    if [ -n "$dest" ]; then cp "{manifest_path.as_posix()}" "$dest"; else cat "{manifest_path.as_posix()}"; fi
    exit 0 ;;
  *Patches/files/*)
    cp "{payload_file.as_posix()}" "$dest"
    exit 0 ;;
  http://127.0.0.1*)
    exit 0 ;;
  *) exit 1 ;;
esac
""",
        )
        mock_curl.chmod(0o755)
        mock_ubus = write_lf(bin_dir / "ubus", "#!/bin/sh\necho '{\"model\":\"AP3000M\"}'\n")
        mock_ubus.chmod(0o755)

        cli = str(REPO / "root/usr/sbin/zwrt-fix")
        chk = json.loads(subprocess.check_output(["sh", cli, "check", "--cache"], env=env, text=True))
        self.assertTrue(chk["ok"])
        by_id = {p["id"]: p for p in chk["patches"]}
        self.assertTrue(by_id["fix-20261222-crit"]["eligible"])
        self.assertFalse(by_id["fix-20261222-other-model"]["eligible"])
        self.assertTrue(by_id["fix-20261222-unbounded"]["eligible"])

        # Assert manifest.json was NEVER fetched via any mirror
        urls = url_log.read_text(encoding="utf-8").splitlines()
        manifest_urls = [u for u in urls if "manifest.json" in u]
        self.assertTrue(manifest_urls, "manifest.json should have been fetched")
        for u in manifest_urls:
            self.assertTrue(
                u.startswith("https://api.github.com/") or u.startswith("https://raw.githubusercontent.com/"),
                f"Manifest fetched via untrusted URL: {u}",
            )

        # Assert cache file written for zwrt-dash
        cache_data = json.loads(Path(env["ZWRT_FIX_CACHE"]).read_text(encoding="utf-8"))
        self.assertEqual(cache_data["critical_count"], 1)
        self.assertGreaterEqual(cache_data["pending_count"], 2)

        # Verify SHA-256 mismatch is rejected even if payload downloaded via mirror
        bad_res = subprocess.run(["sh", cli, "apply", "fix-20261222-badsha"], env=env, capture_output=True, text=True)
        self.assertNotEqual(bad_res.returncode, 0)
        self.assertIn("SHA-256", json.loads(bad_res.stdout)["error"])
        self.assertFalse((sr / "usr/sbin/zwrt-badsha").exists())

        # Verify payload URL WAS accelerated via mirror when use_mirror=1
        payload_urls = [u for u in url_log.read_text(encoding="utf-8").splitlines() if "Patches/files/" in u]
        self.assertTrue(any("ghfast.top" in u or "gh-proxy" in u or "ghproxy" in u for u in payload_urls))

        # Test YY.MM.DD parsing with preview- prefix
        write_lf(sr / "etc/ap3000m-build.tag", "preview-AP3000M-26.12.22\n")
        chk2 = json.loads(subprocess.check_output(["sh", cli, "check"], env=env, text=True))
        by_id2 = {p["id"]: p for p in chk2["patches"]}
        self.assertTrue(by_id2["fix-20261222-crit"]["eligible"])

        # Test fail-closed when build tag is missing/unparseable on bounded patch
        write_lf(sr / "etc/ap3000m-build.tag", "custom-dev-snapshot\n")
        chk3 = json.loads(subprocess.check_output(["sh", cli, "check"], env=env, text=True))
        by_id3 = {p["id"]: p for p in chk3["patches"]}
        self.assertFalse(by_id3["fix-20261222-crit"]["eligible"])
        self.assertTrue(by_id3["fix-20261222-unbounded"]["eligible"])

    def test_security_rejections_and_atomic_lifecycle(self):
        sr, bin_dir, env = make_env(self.tmp)
        orig_file = write_lf(sr / "usr/sbin/zwrt-target", "#!/bin/sh\necho v1\n")
        orig_file.chmod(0o755)

        good_sh = b"#!/bin/sh\necho v2\n"
        bad_sh = b"#!/bin/sh\nif [ 1 = 1 ; then\n"
        bad_json = b"{broken json"

        f_good = self.tmp / "good.sh"
        f_good.write_bytes(good_sh)
        f_badsh = self.tmp / "bad.sh"
        f_badsh.write_bytes(bad_sh)
        f_badjson = self.tmp / "bad.json"
        f_badjson.write_bytes(bad_json)

        manifest = {
            "schema": 1,
            "updated_at": "2026-12-22T00:00:00Z",
            "patches": [
                {
                    "id": "fix-good-01",
                    "title": "正常补丁",
                    "summary": "更新目标脚本并新增辅助文件",
                    "severity": "recommended",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": ["rpcd"],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/usr/sbin/zwrt-target", "mode": "0755", "sha256": sha256_bytes(good_sh)},
                        {"src": "Patches/files/good.sh", "dst": "/usr/sbin/zwrt-added", "mode": "0755", "sha256": sha256_bytes(good_sh)},
                    ],
                },
                {
                    "id": "fix-bad-dst-shadow",
                    "title": "非法路径 shadow",
                    "summary": "应被拦截",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/etc/shadow", "mode": "0600", "sha256": sha256_bytes(good_sh)},
                    ],
                },
                {
                    "id": "fix-bad-dst-config",
                    "title": "非法路径 uci config",
                    "summary": "应被拦截",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/etc/config/network", "mode": "0600", "sha256": sha256_bytes(good_sh)},
                    ],
                },
                {
                    "id": "fix-bad-dst-trav",
                    "title": "路径穿越",
                    "summary": "应被拦截",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/usr/sbin/../../etc/passwd", "mode": "0644", "sha256": sha256_bytes(good_sh)},
                    ],
                },
                {
                    "id": "fix-bad-svc",
                    "title": "非法服务重载",
                    "summary": "应被拦截",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": ["dropbear"],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/usr/sbin/zwrt-target", "mode": "0755", "sha256": sha256_bytes(good_sh)},
                    ],
                },
                {
                    "id": "fix-bad-sh",
                    "title": "坏 sh 语法",
                    "summary": "应被拦截",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/bad.sh", "dst": "/usr/sbin/zwrt-target", "mode": "0755", "sha256": sha256_bytes(bad_sh)},
                    ],
                },
                {
                    "id": "fix-bad-json",
                    "title": "坏 json 语法",
                    "summary": "应被拦截",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/bad.json", "dst": "/usr/share/zwrt-test.json", "mode": "0644", "sha256": sha256_bytes(bad_json)},
                    ],
                },
            ],
        }
        manifest_path = write_lf(self.tmp / "manifest.json", json.dumps(manifest))
        mock_curl = write_lf(
            bin_dir / "curl",
            f"""#!/bin/sh
dest="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) shift; dest="$1" ;;
    http*) url="$1" ;;
  esac
  shift
done
case "$url" in
  *Patches/manifest.json*) if [ -n "$dest" ]; then cp "{manifest_path.as_posix()}" "$dest"; else cat "{manifest_path.as_posix()}"; fi; exit 0 ;;
  *Patches/files/good.sh*) cp "{f_good.as_posix()}" "$dest"; exit 0 ;;
  *Patches/files/bad.sh*) cp "{f_badsh.as_posix()}" "$dest"; exit 0 ;;
  *Patches/files/bad.json*) cp "{f_badjson.as_posix()}" "$dest"; exit 0 ;;
  http://127.0.0.1*) exit 0 ;;
  *) exit 1 ;;
esac
""",
        )
        mock_curl.chmod(0o755)
        mock_ubus = write_lf(bin_dir / "ubus", "#!/bin/sh\necho '{\"ok\":true}'\n")
        mock_ubus.chmod(0o755)

        cli = str(REPO / "root/usr/sbin/zwrt-fix")
        for bad_id in ("fix-bad-dst-shadow", "fix-bad-dst-config", "fix-bad-dst-trav", "fix-bad-svc", "fix-bad-sh", "fix-bad-json"):
            res = subprocess.run(["sh", cli, "apply", bad_id], env=env, capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0, f"{bad_id} should have failed")
            self.assertFalse(json.loads(res.stdout)["ok"], f"{bad_id} ok should be false")
        # Original file untouched
        self.assertEqual(orig_file.read_text(encoding="utf-8"), "#!/bin/sh\necho v1\n")

        # Preflight + Apply + Audit
        pf = json.loads(subprocess.check_output(["sh", cli, "preflight", "fix-good-01"], env=env, text=True))
        self.assertTrue(pf["ok"])
        self.assertEqual(len(pf["files"]), 2)

        ap = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-good-01"], env=env, text=True))
        self.assertTrue(ap["ok"])
        self.assertEqual(orig_file.read_text(encoding="utf-8"), "#!/bin/sh\necho v2\n")
        self.assertTrue((sr / "usr/sbin/zwrt-added").is_file())

        # Tamper guard: externally modify target file (e.g. zwrt-store hot-update) -> undo without --force must fail
        write_lf(orig_file, "#!/bin/sh\necho modified_by_store\n")
        undo_blocked = subprocess.run(["sh", cli, "undo", "fix-good-01"], env=env, capture_output=True, text=True)
        self.assertNotEqual(undo_blocked.returncode, 0)
        ub_data = json.loads(undo_blocked.stdout)
        self.assertFalse(ub_data["ok"])
        self.assertIn("/usr/sbin/zwrt-target", ub_data.get("conflicts", []))
        self.assertIn("modified_by_store", orig_file.read_text(encoding="utf-8"))

        # Undo with --force succeeds, restores v1, removes added file
        undo_force = json.loads(subprocess.check_output(["sh", cli, "undo", "fix-good-01", "--force"], env=env, text=True))
        self.assertTrue(undo_force["ok"])
        self.assertEqual(orig_file.read_text(encoding="utf-8"), "#!/bin/sh\necho v1\n")
        self.assertFalse((sr / "usr/sbin/zwrt-added").exists())

        aud = json.loads(subprocess.check_output(["sh", cli, "audit", "20"], env=env, text=True))
        self.assertTrue(aud["ok"])
        actions = [e["action"] for e in aud["entries"]]
        self.assertIn("apply", actions)
        self.assertIn("undo", actions)

    def test_boot_sysupgrade_reset_powerloss_and_reboot_watchdog(self):
        sr, bin_dir, env = make_env(self.tmp)
        cli = str(REPO / "root/usr/sbin/zwrt-fix")

        # (a) Cross-sysupgrade state reset: build_tag changed -> purge stale state, DO NOT touch new firmware file
        target = write_lf(sr / "usr/sbin/zwrt-fw-file", "NEW_FW_CONTENT\n")
        stale_dir = sr / "etc/zwrt-fix"
        (stale_dir / "applied").mkdir(parents=True, exist_ok=True)
        (stale_dir / "backups").mkdir(parents=True, exist_ok=True)
        # Create stale backup containing OLD_FW_CONTENT
        old_tmp = self.tmp / "old_tree"
        write_lf(old_tmp / "usr/sbin/zwrt-fw-file", "OLD_FW_CONTENT\n")
        with tarfile.open(stale_dir / "backups/fix-old.tar.gz", "w:gz") as tf:
            tf.add(old_tmp / "usr/sbin/zwrt-fw-file", arcname="usr/sbin/zwrt-fw-file")
        write_lf(stale_dir / "applied/fix-old.json", json.dumps({"id": "fix-old", "build_tag": "AP3000M-20261201"}))
        write_lf(stale_dir / "pending.json", json.dumps({"id": "fix-old", "build_tag": "AP3000M-20261201"}))
        write_lf(stale_dir / "reboot-watch.json", json.dumps({"id": "fix-old", "build_tag": "AP3000M-20261201"}))

        boot_sys = json.loads(subprocess.check_output(["sh", cli, "boot"], env=env, text=True))
        self.assertTrue(boot_sys["ok"])
        self.assertEqual(target.read_text(encoding="utf-8"), "NEW_FW_CONTENT\n")
        self.assertFalse((stale_dir / "applied/fix-old.json").exists())
        self.assertFalse((stale_dir / "backups/fix-old.tar.gz").exists())
        self.assertFalse((stale_dir / "pending.json").exists())
        self.assertFalse((stale_dir / "reboot-watch.json").exists())
        aud = json.loads(subprocess.check_output(["sh", cli, "audit", "10"], env=env, text=True))
        self.assertTrue(any(e["action"] == "sysupgrade_state_reset" for e in aud["entries"]))

        # (b) Same-firmware power-loss rollback
        write_lf(target, "CORRUPTED_PARTIAL\n")
        with tarfile.open(stale_dir / "backups/fix-pwr.tar.gz", "w:gz") as tf:
            tf.add(old_tmp / "usr/sbin/zwrt-fw-file", arcname="usr/sbin/zwrt-fw-file")
        write_lf(
            stale_dir / "pending.json",
            json.dumps({
                "id": "fix-pwr",
                "build_tag": "AP3000M-immortalwrt-master-20261222-repack-abc",
                "added": [],
            }),
        )
        boot_pwr = json.loads(subprocess.check_output(["sh", cli, "boot"], env=env, text=True))
        self.assertTrue(boot_pwr["ok"])
        self.assertEqual(target.read_text(encoding="utf-8"), "OLD_FW_CONTENT\n")
        self.assertFalse((stale_dir / "pending.json").exists())
        aud2 = json.loads(subprocess.check_output(["sh", cli, "audit", "10"], env=env, text=True))
        self.assertTrue(any(e["action"] == "boot_auto_rollback" for e in aud2["entries"]))

        # (c) Reboot-required patch -> post-boot watchdog fail rollback & healthy verification
        write_lf(target, "#!/bin/sh\necho before_reboot_patch\n")
        rb_sh = b"#!/bin/sh\necho after_reboot_patch\n"
        f_rb = self.tmp / "rb.sh"
        f_rb.write_bytes(rb_sh)
        manifest = {
            "schema": 1,
            "updated_at": "2026-12-22T00:00:00Z",
            "patches": [
                {
                    "id": "fix-reboot-01",
                    "title": "需重启补丁",
                    "summary": "验证重启后看门狗",
                    "severity": "critical",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": True,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/rb.sh", "dst": "/usr/sbin/zwrt-fw-file", "mode": "0755", "sha256": sha256_bytes(rb_sh)}
                    ],
                }
            ],
        }
        m_path = write_lf(self.tmp / "manifest_rb.json", json.dumps(manifest))
        probe_flag = self.tmp / "probe_health"
        probe_flag.write_text("fail\n", encoding="utf-8")

        mock_curl = write_lf(
            bin_dir / "curl",
            f"""#!/bin/sh
dest="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) shift; dest="$1" ;;
    http*) url="$1" ;;
  esac
  shift
done
case "$url" in
  *Patches/manifest.json*) if [ -n "$dest" ]; then cp "{m_path.as_posix()}" "$dest"; else cat "{m_path.as_posix()}"; fi; exit 0 ;;
  *Patches/files/rb.sh*) cp "{f_rb.as_posix()}" "$dest"; exit 0 ;;
  http://127.0.0.1*)
    [ "$(cat "{probe_flag.as_posix()}" 2>/dev/null)" = "ok" ] && exit 0 || exit 1 ;;
  *) exit 1 ;;
esac
""",
        )
        mock_curl.chmod(0o755)
        mock_ubus = write_lf(bin_dir / "ubus", f'#!/bin/sh\n[ "$(cat "{probe_flag.as_posix()}" 2>/dev/null)" = "ok" ] && echo "{{}}" && exit 0 || exit 1\n')
        mock_ubus.chmod(0o755)

        ap = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-reboot-01"], env=env, text=True))
        self.assertTrue(ap["ok"])
        self.assertTrue((stale_dir / "reboot-watch.json").is_file())

        # Boot with failing probe -> auto rollback!
        boot_fail = json.loads(subprocess.check_output(["sh", cli, "boot"], env=env, text=True))
        self.assertTrue(boot_fail["ok"])
        self.assertIn("before_reboot_patch", target.read_text(encoding="utf-8"))
        self.assertFalse((stale_dir / "reboot-watch.json").exists())
        aud3 = json.loads(subprocess.check_output(["sh", cli, "audit", "20"], env=env, text=True))
        self.assertTrue(any(e.get("reason") == "watchdog_rollback" for e in aud3["entries"]))

        # Re-apply and boot with healthy probe -> verified=true
        probe_flag.write_text("ok\n", encoding="utf-8")
        ap2 = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-reboot-01"], env=env, text=True))
        self.assertTrue(ap2["ok"])
        boot_ok = json.loads(subprocess.check_output(["sh", cli, "boot"], env=env, text=True))
        self.assertTrue(boot_ok["ok"])
        self.assertIn("after_reboot_patch", target.read_text(encoding="utf-8"))
        self.assertFalse((stale_dir / "reboot-watch.json").exists())
        st_rec = json.loads((stale_dir / "applied/fix-reboot-01.json").read_text(encoding="utf-8"))
        self.assertTrue(st_rec.get("verified"))

    def test_offline_self_heal_and_service_audit(self):
        sr, bin_dir, env = make_env(self.tmp)
        write_lf(sr / "tmp/luci-indexcache.zh-cn.json", "{}")
        (sr / "tmp/luci-modulecache").mkdir(parents=True, exist_ok=True)
        cli = str(REPO / "root/usr/sbin/zwrt-fix")

        for act in ("luci_cache", "net_flush", "ntp_sync", "space_clean", "service_audit"):
            out = json.loads(subprocess.check_output(["sh", cli, "heal", act], env=env, text=True))
            self.assertTrue(out["ok"], f"heal {act} failed: {out}")

        self.assertFalse((sr / "tmp/luci-indexcache.zh-cn.json").exists())
        bad_svc = subprocess.run(["sh", cli, "service-restart", "dropbear;id"], env=env, capture_output=True, text=True)
        self.assertNotEqual(bad_svc.returncode, 0)

    def test_review_regressions_dark_tokens_mirror_fallback_date_and_oneshot(self):
        # 1) Dark-mode safe theme CSS tokens (zero nonexistent --zwrt-* or bright white fallbacks)
        css = (REPO / "htdocs/luci-static/resources/view/zwrt-fix/overview.css").read_text(encoding="utf-8")
        self.assertNotIn("--zwrt-", css)
        self.assertNotIn("rgba(255, 255, 255", css)
        self.assertIn("var(--surface", css)
        self.assertIn("var(--hairline", css)
        self.assertIn("var(--brand", css)
        self.assertIn("prefers-reduced-motion: reduce", css)
        self.assertIn('html[data-aurora-motion="off"]', css)

        # 2) Makefile includes postinst for runtime cache flush & rpcd reload
        mk = (REPO / "Makefile").read_text(encoding="utf-8")
        self.assertIn("define Package/luci-app-zwrt-fix/postinst", mk)

        # 3) parse_build_date does NOT greedily pick trailing non-date digits after real YYYYMMDD
        sr, bin_dir, env = make_env(self.tmp)
        write_lf(sr / "etc/ap3000m-build.tag", "AP3000M-20261222-build-20999999\n")
        cli = str(REPO / "root/usr/sbin/zwrt-fix")
        st = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertEqual(st["build_date"], "20261222")

        # 4) Mirror returns HTTP 200 poisoned HTML (wrong SHA) -> falls back to official GitHub and succeeds!
        good_sh = b"#!/bin/sh\necho authentic\n"
        good_sha = sha256_bytes(good_sh)
        f_good = self.tmp / "good_fb.sh"
        f_good.write_bytes(good_sh)
        f_poison = self.tmp / "poison.html"
        f_poison.write_bytes(b"<html>mirror rate limited</html>\n")
        manifest = {
            "schema": 1,
            "updated_at": "2026-12-22T00:00:00Z",
            "patches": [
                {
                    "id": "fix-fallback-01",
                    "title": "镜像回退测试",
                    "summary": "验证镜像脏包回退直连",
                    "severity": "recommended",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/usr/sbin/zwrt-fb-test", "mode": "0755", "sha256": good_sha}
                    ],
                },
                {
                    "id": "fix-trailing-slash",
                    "title": "尾部斜杠拒绝",
                    "summary": "拒绝目录路径",
                    "severity": "optional",
                    "models": ["all"],
                    "min_build": "",
                    "max_build": "",
                    "reboot_required": False,
                    "reload_services": [],
                    "files": [
                        {"src": "Patches/files/good.sh", "dst": "/usr/", "mode": "0755", "sha256": good_sha}
                    ],
                },
            ],
        }
        m_path = write_lf(self.tmp / "manifest_fb.json", json.dumps(manifest))
        write_lf(
            bin_dir / "curl",
            f"""#!/bin/sh
dest="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) shift; dest="$1" ;;
    http*) url="$1" ;;
  esac
  shift
done
case "$url" in
  *Patches/manifest.json*) if [ -n "$dest" ]; then cp "{m_path.as_posix()}" "$dest"; else cat "{m_path.as_posix()}"; fi; exit 0 ;;
  *ghfast.top*|*gh-proxy*|*ghproxy*) cp "{f_poison.as_posix()}" "$dest"; exit 0 ;;
  https://raw.githubusercontent.com/*Patches/files/good.sh*) cp "{f_good.as_posix()}" "$dest"; exit 0 ;;
  http://127.0.0.1*) exit 0 ;;
  *) exit 1 ;;
esac
""",
        ).chmod(0o755)
        write_lf(bin_dir / "ubus", "#!/bin/sh\necho '{}'\n").chmod(0o755)

        ap = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-fallback-01"], env=env, text=True))
        self.assertTrue(ap["ok"], ap)
        self.assertIn("authentic", (sr / "usr/sbin/zwrt-fb-test").read_text(encoding="utf-8"))

        # 5) Trailing slash dst rejected
        ts_res = subprocess.run(["sh", cli, "apply", "fix-trailing-slash"], env=env, capture_output=True, text=True)
        self.assertNotEqual(ts_res.returncode, 0)

        # 6) service_audit marks zero-resident zwrt-behav & zwrt-pbr as mode=oneshot
        sa = json.loads(subprocess.check_output(["sh", cli, "service-audit"], env=env, text=True))
        by_name = {s["name"]: s for s in sa["services"]}
        self.assertEqual(by_name["zwrt-behav"].get("mode"), "oneshot")
        self.assertEqual(by_name["zwrt-pbr"].get("mode"), "oneshot")

        # 7) No FD 9 lock leak into background watchdog (`9>&-` present) & cmd_undo uses flock
        cli_src = (REPO / "root/usr/sbin/zwrt-fix").read_text(encoding="utf-8")
        self.assertIn("9>&-", cli_src)
        self.assertIn("cmd_undo() (", cli_src)

    def test_v110_watchdog_live_state_async_pid_precedence_and_undo(self):
        import time as _time
        sr, bin_dir, env = make_env(self.tmp)
        cli = str(REPO / "root/usr/sbin/zwrt-fix")

        # 1) Fresh status returns version 1.2.0 and standby watchdog
        st0 = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertEqual(st0["version"], "1.2.0")
        self.assertEqual(st0["watchdog"]["state"], "standby")

        # Seed manifest with ok, fail, reboot, and async patches
        payload = b"#!/bin/sh\necho ok\n"
        psha = sha256_bytes(payload)
        pf = self.tmp / "w_ok.sh"
        pf.write_bytes(payload)
        manifest = {
            "schema": 1,
            "updated_at": "2026-12-23T00:00:00Z",
            "patches": [
                {
                    "id": "fix-w-ok", "title": "Watchdog OK", "summary": "ok",
                    "severity": "recommended", "models": ["all"], "min_build": "", "max_build": "",
                    "reboot_required": False, "reload_services": [],
                    "files": [{"src": "Patches/files/w.sh", "dst": "/usr/sbin/zwrt-w-ok", "mode": "0755", "sha256": psha}],
                },
                {
                    "id": "fix-w-fail", "title": "Watchdog Fail", "summary": "fail",
                    "severity": "critical", "models": ["all"], "min_build": "", "max_build": "",
                    "reboot_required": False, "reload_services": [],
                    "files": [{"src": "Patches/files/w.sh", "dst": "/usr/sbin/zwrt-w-fail", "mode": "0755", "sha256": psha}],
                },
                {
                    "id": "fix-w-rb", "title": "Watchdog Reboot", "summary": "rb",
                    "severity": "recommended", "models": ["all"], "min_build": "", "max_build": "",
                    "reboot_required": True, "reload_services": [],
                    "files": [{"src": "Patches/files/w.sh", "dst": "/usr/sbin/zwrt-w-rb", "mode": "0755", "sha256": psha}],
                },
                {
                    "id": "fix-w-async", "title": "Watchdog Async", "summary": "async",
                    "severity": "recommended", "models": ["all"], "min_build": "", "max_build": "",
                    "reboot_required": False, "reload_services": [],
                    "files": [{"src": "Patches/files/w.sh", "dst": "/usr/sbin/zwrt-w-async", "mode": "0755", "sha256": psha}],
                },
            ],
        }
        mpath = write_lf(self.tmp / "manifest_w.json", json.dumps(manifest))
        probe_flag = self.tmp / "w_probe"
        probe_flag.write_text("ok\n", encoding="utf-8")
        write_lf(
            bin_dir / "curl",
            f"""#!/bin/sh
dest="" url=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    -o) shift; dest="$1" ;;
    http*) url="$1" ;;
  esac
  shift
done
case "$url" in
  *Patches/manifest.json*) if [ -n "$dest" ]; then cp "{mpath.as_posix()}" "$dest"; else cat "{mpath.as_posix()}"; fi; exit 0 ;;
  *Patches/files/w.sh*) cp "{pf.as_posix()}" "$dest"; exit 0 ;;
  http://127.0.0.1*) [ "$(cat "{probe_flag.as_posix()}" 2>/dev/null)" = "ok" ] && exit 0 || exit 1 ;;
  *) exit 1 ;;
esac
""",
        ).chmod(0o755)
        write_lf(bin_dir / "ubus", f'#!/bin/sh\n[ "$(cat "{probe_flag.as_posix()}" 2>/dev/null)" = "ok" ] && echo "{{}}" && exit 0 || exit 1\n').chmod(0o755)

        # 2) Sync apply -> verified (ok_streak=2)
        ap_ok = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-w-ok"], env=env, text=True))
        self.assertTrue(ap_ok["ok"])
        st_ok = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertEqual(st_ok["watchdog"]["state"], "verified")
        self.assertEqual(st_ok["watchdog"]["ok_streak"], 2)
        self.assertEqual(st_ok["watchdog"]["id"], "fix-w-ok")

        # 3) Failing probe -> rolled_back (fail_streak=3) preserved in status
        probe_flag.write_text("fail\n", encoding="utf-8")
        ap_fail = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-w-fail"], env=env, text=True))
        self.assertTrue(ap_fail["ok"])
        st_fail = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertEqual(st_fail["watchdog"]["state"], "rolled_back")
        self.assertEqual(st_fail["watchdog"]["fail_streak"], 3)
        self.assertEqual(st_fail["watchdog"]["id"], "fix-w-fail")

        # 4) Reboot-required patch clears old WATCH_STATE_FILE so pending_reboot wins
        ap_rb = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-w-rb"], env=env, text=True))
        self.assertTrue(ap_rb["ok"])
        st_rb = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertEqual(st_rb["watchdog"]["state"], "pending_reboot")
        self.assertEqual(st_rb["watchdog"]["id"], "fix-w-rb")
        # Clear reboot-watch for async test
        (sr / "etc/zwrt-fix/reboot-watch.json").unlink(missing_ok=True)

        # 5) Real async apply pre-seeds probing state with real child PID, and mid-watch manual undo aborts cleanly
        probe_flag.write_text("ok\n", encoding="utf-8")
        async_env = dict(env, ZWRT_FIX_WATCH_SYNC="0", ZWRT_FIX_WATCH_INTERVAL="2")
        ap_async = json.loads(subprocess.check_output(["sh", cli, "apply", "fix-w-async"], env=async_env, text=True))
        self.assertTrue(ap_async["ok"])
        self.assertTrue(ap_async["watch_started"])
        st_probe = json.loads(subprocess.check_output(["sh", cli, "status"], env=async_env, text=True))
        self.assertEqual(st_probe["watchdog"]["state"], "probing")
        self.assertEqual(st_probe["watchdog"]["id"], "fix-w-async")
        self.assertGreater(int(st_probe["watchdog"].get("pid", 0)), 0)

        # Manual undo mid-watch clears WATCH_STATE_FILE and background watch must not overwrite it
        undo_res = json.loads(subprocess.check_output(["sh", cli, "undo", "fix-w-async"], env=async_env, text=True))
        self.assertTrue(undo_res["ok"])
        _time.sleep(2.4)
        st_after_undo = json.loads(subprocess.check_output(["sh", cli, "status"], env=async_env, text=True))
        self.assertEqual(st_after_undo["watchdog"]["state"], "standby")

        # 6) Stale probing file (>180s) degrades to timeout
        write_lf(
            sr / "tmp/zwrt-fix-watch.json",
            json.dumps({
                "id": "fix-stale", "state": "probing", "pid": 999999,
                "step": 1, "max_steps": 6, "ok_streak": 1, "ok_target": 2,
                "fail_streak": 0, "fail_limit": 3, "interval_sec": 15,
                "started_at": 1000, "updated_at": 1000, "message": "stale"
            }),
        )
        st_stale = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertEqual(st_stale["watchdog"]["state"], "timeout")

        # 7) Final review fix (Critical #1): manual_undo must verify state=="probing" AND /proc/<pid>/cmdline before kill
        cli_src = (REPO / "root/usr/sbin/zwrt-fix").read_text(encoding="utf-8")
        self.assertIn('/proc/${old_wpid}/cmdline', cli_src)
        self.assertIn('"$ws_undo_state" = "probing"', cli_src)
        self.assertIn('*zwrt-fix*watch*)', cli_src)

        # 8) Final review fix (Important #4): cmd_watch must NOT claim rolled_back when cmd_undo fails (e.g. corrupt backup tarball)
        probe_flag.write_text("fail\n", encoding="utf-8")
        # fix-w-ok is already applied from step #2; corrupt its backup tarball so cmd_undo fails during watchdog rollback
        (sr / "etc/zwrt-fix/backups/fix-w-ok.tar.gz").write_bytes(b"NOT_A_VALID_TAR_GZ")
        subprocess.run(["sh", cli, "watch", "fix-w-ok"], env=dict(env, ZWRT_FIX_WATCH_INTERVAL="0"), capture_output=True, text=True)
        st_corrupt = json.loads(subprocess.check_output(["sh", cli, "status"], env=env, text=True))
        self.assertNotEqual(st_corrupt["watchdog"]["state"], "rolled_back")
        self.assertIn("回滚失败", st_corrupt["watchdog"]["message"])

    def test_v110_js_watchdog_ring_and_service_topology(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node required")
        js_path = (REPO / "htdocs/luci-static/resources/view/zwrt-fix/overview.js").as_posix()
        script = f"""
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync({json.dumps(js_path)}, 'utf8').replace(/^'require .*';$/gm, '');
const view = {{ extend: (obj) => obj }};
const rpc = {{ declare: () => () => Promise.resolve({{}}) }};
const ui = {{ showModal: () => {{}}, hideModal: () => {{}}, addNotification: () => {{}} }};
const L = {{ resource: (p) => p }};
const E = () => ({{}});
const mod = new Function('view', 'rpc', 'ui', 'L', 'E', src)(view, rpc, ui, L, E);

assert.strictEqual(typeof mod.escHtml, 'function');
assert.strictEqual(typeof mod.computeWatchdogViewModel, 'function');
assert.strictEqual(typeof mod.renderWatchdogRingSvg, 'function');
assert.strictEqual(typeof mod.computeServiceTopology, 'function');
assert.strictEqual(typeof mod.renderServiceTopologySvg, 'function');

for (const st of [
  {{ watchdog: {{ state: 'standby', window_sec: 90 }} }},
  {{ watchdog: {{ state: 'pending_reboot', id: 'fix-rb', window_sec: 90 }} }},
  {{ watchdog: {{ state: 'probing', id: 'fix-1', step: 2, max_steps: 6, ok_streak: 1, fail_streak: 0, window_sec: 90, elapsed_sec: 30, message: '<img src=x>' }} }},
  {{ watchdog: {{ state: 'verified', id: 'fix-1', step: 2, max_steps: 6, ok_streak: 2, fail_streak: 0, window_sec: 90, elapsed_sec: 20 }} }},
  {{ watchdog: {{ state: 'rolled_back', id: 'fix-bad', step: 3, max_steps: 6, ok_streak: 0, fail_streak: 3, window_sec: 90, elapsed_sec: 45 }} }},
  {{ watchdog: {{ state: 'timeout', id: 'fix-t', step: 6, max_steps: 6, ok_streak: 1, fail_streak: 1, window_sec: 90, elapsed_sec: 90 }} }},
]) {{
  const vm = mod.computeWatchdogViewModel(st);
  const svg = mod.renderWatchdogRingSvg(vm);
  assert.ok(svg.includes('<svg') && !svg.includes('NaN') && !svg.includes('<img'), 'bad svg for ' + st.watchdog.state);
}}

const vmProbe = mod.computeWatchdogViewModel({{ watchdog: {{ state: 'probing', id: 'fix-1', step: 2, max_steps: 6, ok_streak: 1, fail_streak: 0, window_sec: 90, elapsed_sec: 30 }} }});
assert.strictEqual(vmProbe.probe1, 'done');
assert.strictEqual(vmProbe.probe2, 'active');
assert.strictEqual(vmProbe.remainingSec, 60);

const topo = mod.computeServiceTopology([
  {{ name: 'uhttpd', mode: 'daemon', installed: true, running: true }},
  {{ name: 'rpcd', mode: 'daemon', installed: true, running: true }},
  {{ name: 'dnsmasq', mode: 'daemon', installed: true, running: false }},
  {{ name: 'firewall', mode: 'daemon', installed: true, running: true }},
  {{ name: 'fm350d', mode: 'daemon', installed: false, running: false }},
  {{ name: 'zwrt-fancontrol', mode: 'daemon', installed: true, running: true }},
  {{ name: 'zwrt-behav', mode: 'oneshot', installed: true, running: false }},
  {{ name: 'zwrt-pbr', mode: 'oneshot', installed: true, running: true }},
  {{ name: 'custom-extra', mode: 'daemon', installed: true, running: true }}
]);
assert.strictEqual(topo.tiers.length, 3);
assert.strictEqual(topo.tiers[0].status, 'ok');
assert.strictEqual(topo.tiers[1].status, 'bad');
assert.strictEqual(topo.tiers[2].status, 'ok');
assert.strictEqual(topo.tiers[2].items.length, 4);
const tSvg = mod.renderServiceTopologySvg(topo);
assert.ok(tSvg.includes('<svg') && tSvg.includes('overflow="hidden"') && tSvg.includes('✓') && tSvg.includes('✕'));

// Final review fix (Important #2): probing poll updates dedicated #zfx-wd-host instead of recreating entire Patches tab
assert.ok(src.includes('zfx-wd-host'), 'must use dedicated zfx-wd-host container for in-place watchdog updates');
assert.ok(src.includes('renderWatchdogCard'), 'must separate watchdog card rendering from full tab rebuild');
console.log('fix-viz-ok');
"""
        res = subprocess.run([node, "-e", script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertIn("fix-viz-ok", res.stdout)

    def test_v120_flowtable_flush_11_services_config_audit_and_redacted_diag(self):
        sr, bin_dir, env = make_env(self.tmp)
        cli = str(REPO / "root/usr/sbin/zwrt-fix")
        exec_env = dict(env, ZWRT_FIX_TEST_EXEC="1")

        # 1) net_flush runs nft flush flowtable inet fw4 ft BEFORE conntrack -F and dnsmasq reload
        call_log = self.tmp / "net_flush.log"
        write_lf(
            bin_dir / "nft",
            f'#!/bin/sh\nprintf "nft %s\\n" "$*" >> "{call_log.as_posix()}"\nexit 0\n',
        ).chmod(0o755)
        write_lf(
            bin_dir / "conntrack",
            f'#!/bin/sh\nprintf "conntrack %s\\n" "$*" >> "{call_log.as_posix()}"\nexit 0\n',
        ).chmod(0o755)
        (sr / "etc/init.d").mkdir(parents=True, exist_ok=True)
        write_lf(
            sr / "etc/init.d/dnsmasq",
            f'#!/bin/sh\nprintf "dnsmasq-init %s\\n" "$*" >> "{call_log.as_posix()}"\nexit 0\n',
        ).chmod(0o755)
        nf = json.loads(subprocess.check_output(["sh", cli, "heal", "net_flush"], env=exec_env, text=True))
        self.assertTrue(nf["ok"], nf)
        self.assertTrue(nf.get("flowtable_flushed"))
        self.assertTrue(nf.get("conntrack_flushed"))
        self.assertTrue(nf.get("dnsmasq_reloaded"))
        lines = call_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines, ["nft flush flowtable inet fw4 ft", "conntrack -F", "dnsmasq-init reload"])

        # 2) Full 11-service audit + zwrt-ledsched fallback restart + Node 3-tier topology mapping
        for svc in ("uhttpd", "rpcd", "cron", "firewall", "network", "fm350d", "zwrt-fancontrol", "zwrt-behav", "zwrt-pbr"):
            write_lf(sr / f"etc/init.d/{svc}", "#!/bin/sh\nexit 0\n").chmod(0o755)
        led_log = self.tmp / "ledsched.log"
        (sr / "usr/bin").mkdir(parents=True, exist_ok=True)
        write_lf(
            sr / "usr/bin/zwrt-ledsched",
            f'#!/bin/sh\nprintf "ledsched %s\\n" "$*" >> "{led_log.as_posix()}"\nexit 0\n',
        ).chmod(0o755)
        write_lf(
            bin_dir / "zwrt-ledsched",
            f'#!/bin/sh\nprintf "ledsched %s\\n" "$*" >> "{led_log.as_posix()}"\nexit 0\n',
        ).chmod(0o755)
        sa = json.loads(subprocess.check_output(["sh", cli, "service-audit"], env=env, text=True))
        self.assertTrue(sa["ok"])
        expected_11 = [
            "uhttpd", "rpcd", "cron", "dnsmasq", "firewall", "network",
            "fm350d", "zwrt-fancontrol", "zwrt-behav", "zwrt-pbr", "zwrt-ledsched",
        ]
        by_name = {s["name"]: s for s in sa["services"]}
        self.assertEqual(set(by_name.keys()), set(expected_11))
        self.assertEqual(by_name["zwrt-ledsched"]["mode"], "oneshot")
        self.assertTrue(by_name["zwrt-ledsched"]["installed"])

        lr = json.loads(subprocess.check_output(["sh", cli, "service-restart", "zwrt-ledsched"], env=exec_env, text=True))
        self.assertTrue(lr["ok"])
        self.assertEqual(led_log.read_text(encoding="utf-8").splitlines(), ["ledsched sync-cron", "ledsched apply"])

        node = shutil.which("node")
        if node:
            js_path = (REPO / "htdocs/luci-static/resources/view/zwrt-fix/overview.js").as_posix()
            topo_script = f"""
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync({json.dumps(js_path)}, 'utf8').replace(/^'require .*';$/gm, '');
const mod = new Function('view', 'rpc', 'ui', 'L', 'E', src)(
  {{ extend: (o) => o }}, {{ declare: () => () => Promise.resolve({{}}) }},
  {{ showModal: () => {{}}, hideModal: () => {{}}, addNotification: () => {{}} }},
  {{ resource: (p) => p }}, () => ({{}})
);
const svcs = {json.dumps(sa["services"])};
const topo = mod.computeServiceTopology(svcs);
assert.strictEqual(topo.tiers[0].items.length, 3, 'control tier must have uhttpd/rpcd/cron');
assert.strictEqual(topo.tiers[1].items.length, 4, 'network tier must have dnsmasq/firewall/network/fm350d');
assert.strictEqual(topo.tiers[2].items.length, 4, 'modules tier must have 4 zwrt modules');
for (const tier of topo.tiers) {{
  for (const it of tier.items) {{
    assert.notStrictEqual(it.label, it.name, 'missing SERVICE_META label for ' + it.name);
  }}
}}
assert.ok(src.includes('?v=1.2.0'), 'overview.js must bump CSS ?v=1.2.0');
assert.ok(src.includes('config_audit') && src.includes('diag_bundle'), 'overview.js must wire config_audit and diag_bundle');
console.log('topo-11-ok');
"""
            res_n = subprocess.run([node, "-e", topo_script], capture_output=True, text=True)
            self.assertEqual(res_n.returncode, 0, res_n.stderr + res_n.stdout)
            self.assertIn("topo-11-ok", res_n.stdout)

        # 3) config-audit: live /var/etc/dnsmasq.conf.*, broken UCI, malformed cron, ignoring -opkg & hidden
        (sr / "var/etc").mkdir(parents=True, exist_ok=True)
        dm_conf = write_lf(sr / "var/etc/dnsmasq.conf.cfg01411c", "port=53\n")
        write_lf(sr / "etc/config/network", "config interface 'lan'\n\toption ipaddr '192.168.88.1'\n")
        write_lf(sr / "etc/config/broken", "config bad 'x\n")
        write_lf(sr / "etc/config/network-opkg", "BROKEN OPKG FILE MUST BE IGNORED\n")
        write_lf(sr / "etc/config/network.apk-new", "BROKEN APK-NEW FILE MUST BE IGNORED\n")
        write_lf(sr / "etc/config/firewall.zwrt-bak", "BROKEN ZWRT-BAK FILE MUST BE IGNORED\n")
        write_lf(sr / "etc/config/.hidden", "HIDDEN MUST BE IGNORED\n")
        (sr / "etc/crontabs").mkdir(parents=True, exist_ok=True)
        write_lf(sr / "etc/crontabs/root", "# comment\n45 4 * * * /usr/sbin/zwrt-fix check --cache\n1 2 /bin/broken\n")

        dm_log = self.tmp / "dnsmasq.log"
        uci_log = self.tmp / "uci.log"
        write_lf(bin_dir / "fw4", "#!/bin/sh\necho 'fw4 syntax ok'\nexit 0\n").chmod(0o755)
        write_lf(
            bin_dir / "dnsmasq",
            f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{dm_log.as_posix()}"\necho "dnsmasq: syntax check OK."\nexit 0\n',
        ).chmod(0o755)
        write_lf(
            bin_dir / "uci",
            f"""#!/bin/sh
printf "%s\\n" "$*" >> "{uci_log.as_posix()}"
for a in "$@"; do
  if [ "$a" = "broken" ]; then
    echo "uci: Parse error (unterminated string) at line 1" >&2
    exit 1
  fi
done
echo "ok"
exit 0
""",
        ).chmod(0o755)

        ca_fail = json.loads(subprocess.check_output(["sh", cli, "config-audit"], env=exec_env, text=True))
        self.assertTrue(ca_fail["ok"])
        self.assertFalse(ca_fail["all_passed"])
        checks_by_id = {c["id"]: c for c in ca_fail["checks"]}
        self.assertEqual(checks_by_id["fw4"]["status"], "pass")
        self.assertEqual(checks_by_id["dnsmasq"]["status"], "pass")
        self.assertIn(f"-C {dm_conf.as_posix()}", dm_log.read_text(encoding="utf-8"))
        self.assertEqual(checks_by_id["uci"]["status"], "fail")
        self.assertIn("broken", checks_by_id["uci"]["detail"])
        uci_calls = uci_log.read_text(encoding="utf-8")
        self.assertNotIn("network-opkg", uci_calls)
        self.assertNotIn("network.apk-new", uci_calls)
        self.assertNotIn("firewall.zwrt-bak", uci_calls)
        self.assertNotIn(".hidden", uci_calls)
        self.assertEqual(checks_by_id["cron"]["status"], "fail")
        self.assertIn("3", checks_by_id["cron"]["detail"])

        # Heal config_audit wrapper + clean state + bare dnsmasq --test fallback
        (sr / "etc/config/broken").unlink()
        write_lf(sr / "etc/crontabs/root", "# ok\n45 4 * * * /usr/sbin/zwrt-fix check --cache\n")
        dm_conf.unlink()
        dm_log.write_text("", encoding="utf-8")
        ca_ok = json.loads(subprocess.check_output(["sh", cli, "heal", "config_audit"], env=exec_env, text=True))
        self.assertTrue(ca_ok["ok"])
        self.assertTrue(ca_ok["all_passed"], ca_ok)
        self.assertIn("--test", dm_log.read_text(encoding="utf-8"))
        self.assertNotIn("-C", dm_log.read_text(encoding="utf-8"))

        # 4) diag-bundle zero-leak redaction + BusyBox ip fallback + 96 KB cap
        write_lf(sr / "etc/shadow", "root:$6$SHADOW_LEAK_XYZ:19000:0:99999:7:::\n")
        write_lf(sr / "etc/zwrt-ota/github_token", "ghp_OTA_TOKEN_LEAK_999\n")
        write_lf(sr / "etc/zwrt-store/github_token", "ghp_STORE_TOKEN_LEAK_888\n")
        write_lf(sr / "etc/dropbear/dropbear_ed25519_host_key", "DROPBEAR_PRIV_LEAK\n")
        write_lf(sr / "etc/uhttpd.key", "UHTTPD_PRIV_LEAK\n")
        write_lf(sr / "etc/openclash/config/sub.yaml", "OPENCLASH_SUB_LEAK\n")
        write_lf(
            sr / "etc/config/network",
            "config interface 'lan'\n"
            "\toption ipaddr '192.168.88.1'\n"
            "\toption netmask '255.255.255.0'\n"
            "config interface 'wan'\n"
            "\toption proto 'pppoe'\n"
            "\toption username '13800138000@163.gd'\n"
            "\toption password 's3cr3t_pppoe_pw'\n",
        )
        write_lf(
            sr / "etc/config/wireless",
            "config wifi-iface 'default_radio0'\n"
            "\toption ssid 'ZWRT-Home-5G'\n"
            "\toption key 'wifipass_99'\n"
            "\toption wifi_key 'wk_secret_5'\n"
            "\toption auth_pass 'ap_secret_6'\n",
        )
        write_lf(
            bin_dir / "ip",
            """#!/bin/sh
if [ "$1" = "-br" ]; then
  echo "Option '-br' is unknown" >&2
  exit 1
fi
cat <<'EOF'
1: lo: <LOOPBACK,UP>
    inet 127.0.0.1/8 scope host lo
    inet6 ::1/128 scope host
2: br-lan: <BROADCAST,UP>
    link/ether aa:bb:cc:11:22:33 brd ff:ff:ff:ff:ff:ff
    inet 192.168.88.1/24 scope global br-lan
    inet6 fd00::1/64 scope global
    inet6 fe80::1/64 scope link
3: pppoe-wan: <POINTOPOINT,UP>
    inet 203.0.113.42/32 scope global pppoe-wan
    inet 100.64.1.2/32 scope global cgnat
    inet6 240e:390:1234::5/64 scope global
EOF
""",
        ).chmod(0o755)
        log_payload = self.tmp / "logread.txt"
        write_lf(
            log_payload,
            "Sat Dec 27 12:00:00 kern.info curl: Authorization: Bearer ghp_secret123\n"
            "Sat Dec 27 12:00:01 kern.info fetch: https://admin:topsecret@example.com/feed\n"
            "Sat Dec 27 12:00:02 daemon.info fm350d: IMEI: 861234567890123 ICCID=89860123456789012345 IMSI: 460001234567890\n"
            "Sat Dec 27 12:00:03 daemon.info net: lan=10.0.0.1 dmz=172.16.5.1 link=169.254.1.1 any=0.0.0.0 wan=198.51.100.7\n"
            'Sat Dec 27 12:00:04 daemon.info api: {"password":"json_pw_123","token": "ghp_json_tok","api_key":"ak_json_99","username":"138json@isp"}\n'
            "Sat Dec 27 12:00:05 daemon.info oauth: access_token=at_secret_1 client_secret=cs_secret_2 ddns_password=dp_secret_3 session_cookie=sc_secret_4\n"
            "Sat Dec 27 12:00:06 daemon.info safe: bypass=1 monkey=ok author=zwrt hotkey=f1\n",
        )
        write_lf(bin_dir / "logread", f'#!/bin/sh\ncat "{log_payload.as_posix()}"\n').chmod(0o755)
        write_lf(bin_dir / "dmesg", "#!/bin/sh\necho 'Linux kernel boot ok'\n").chmod(0o755)

        diag = json.loads(subprocess.check_output(["sh", cli, "diag-bundle"], env=exec_env, text=True))
        self.assertTrue(diag["ok"], diag)
        self.assertTrue(diag["redacted"])
        content = diag["content"]
        self.assertLessEqual(len(content.encode("utf-8")), 98304)
        self.assertLessEqual(diag["bytes"], 98304)
        for forbidden in (
            "s3cr3t_pppoe_pw", "wifipass_99", "wk_secret_5", "ap_secret_6",
            "13800138000@163.gd", "ghp_secret123", "topsecret",
            "json_pw_123", "ghp_json_tok", "ak_json_99", "138json@isp",
            "at_secret_1", "cs_secret_2", "dp_secret_3", "sc_secret_4",
            "203.0.113.42", "198.51.100.7", "240e:390:1234::5",
            "aa:bb:cc:11:22:33", "861234567890123", "89860123456789012345", "460001234567890",
            "SHADOW_LEAK", "OTA_TOKEN_LEAK", "STORE_TOKEN_LEAK",
            "DROPBEAR_PRIV_LEAK", "UHTTPD_PRIV_LEAK", "OPENCLASH_SUB_LEAK",
        ):
            self.assertNotIn(forbidden, content, f"Secret leaked in diag-bundle: {forbidden}")
        for preserved in (
            "192.168.88.1", "255.255.255.0", "10.0.0.1", "172.16.5.1", "100.64.1.2",
            "127.0.0.1", "169.254.1.1", "0.0.0.0", "fd00::1", "fe80::1",
            "aa:bb:cc:XX:XX:XX", "ZWRT-Home-5G", "bypass=1", "monkey=ok", "author=zwrt", "hotkey=f1",
            "[REDACTED]", "[REDACTED_IP4]", "[REDACTED_IP6]",
        ):
            self.assertIn(preserved, content, f"Expected safe value missing in diag-bundle: {preserved}")

        # Review fix (Minor #1 promoted): diag-bundle temp files use umask 077 + trap cleanup
        fix_src = (REPO / "root/usr/sbin/zwrt-fix").read_text(encoding="utf-8")
        self.assertIn("trap 'rm -f \"${raw_f:-}\" \"${red_f:-}\" \"${cap_f:-}\"' EXIT INT TERM", fix_src)

        # Verify 96 KB cap truncation (150 lines x 1000B = 150 KB > 96 KB)
        write_lf(log_payload, ("A" * 1000 + "\n") * 150)
        diag_big = json.loads(subprocess.check_output(["sh", cli, "diag-bundle"], env=exec_env, text=True))
        self.assertTrue(diag_big["ok"])
        self.assertTrue(diag_big["truncated"])
        self.assertLessEqual(len(diag_big["content"].encode("utf-8")), 98304)


@unittest.skipUnless(UCODE, "ucode runtime required")
class ZwrtFixRpcTests(unittest.TestCase):
    def test_ucode_rpcd_contract(self):
        source = (REPO / "root/usr/share/rpcd/ucode/zwrt-fix.uc").read_text(encoding="utf-8")
        source = re.sub(r"^import .*?;$", "", source, flags=re.M)
        harness = """
let calls = [], mock_out = '{"ok":true}';
function popen(cmd, mode) {
    push(calls, cmd);
    return { read: function() { return mock_out; }, close: function() { return 0; } };
}
function load_mod() {
""" + source + """
}
let api = load_mod()['luci.zwrt_fix'];
assert(api.status.call().ok == true);
assert(api.apply.call({ args: { id: '../bad' } }).ok == false);
assert(api.apply.call({ args: { id: 'fix-20261222-test' } }).ok == true);
assert(api.undo.call({ args: { id: 'bad;id', force: false } }).ok == false);
assert(api.undo.call({ args: { id: 'fix-20261222-test', force: true } }).ok == true);
assert(api.heal.call({ args: { action: 'rm -rf /' } }).ok == false);
assert(api.heal.call({ args: { action: 'luci_cache' } }).ok == true);
assert(api.heal.call({ args: { action: 'config_audit' } }).ok == true);
assert(api.config_audit.call().ok == true);
assert(api.diag_bundle.call().ok == true);
assert(api.service_restart.call({ args: { service: 'dropbear' } }).ok == false);
assert(api.service_restart.call({ args: { service: 'rpcd' } }).ok == true);
assert(api.set_config.call({ args: { repo: 'bad repo;id', branch: 'main', use_mirror: true, auto_check: true } }).ok == false);
assert(api.set_config.call({ args: { repo: 'AA9skillz-BN/OpenWRT-CI', branch: 'main', use_mirror: true, auto_check: true } }).ok == true);
print('zwrt-fix rpc verified\\n');
"""
        with tempfile.TemporaryDirectory() as tmp:
            sc = write_lf(Path(tmp) / "rpc.uc", harness)
            args = [UCODE]
            if UCODE_LIB:
                args += ["-L", UCODE_LIB]
            args.append(str(sc))
            res = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            self.assertIn("zwrt-fix rpc verified", res.stdout)


if __name__ == "__main__":
    unittest.main()
