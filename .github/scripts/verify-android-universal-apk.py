import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

from android_signing import verify_android_signing

expected_certificate_sha256 = os.environ.get("EXPECTED_CERTIFICATE_SHA256") or None

config = json.loads(Path("app.json").read_text(encoding="utf-8"))["expo"]
version = config["version"]
build = config["android"]["versionCode"]
if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+_-]*", version):
    raise ValueError("Invalid expo.version for an APK filename")
if type(build) is not int or not 1 <= build <= 2100000000:
    raise ValueError("Invalid expo.android.versionCode")

expected_abis = {"armeabi-v7a", "arm64-v8a"}
release = Path("android/app/build/outputs/apk/release")
metadata = json.loads((release / "output-metadata.json").read_text(encoding="utf-8"))
elements = metadata["elements"]
if len(elements) != 1:
    raise ValueError(f"Expected exactly one universal APK output, got {len(elements)}")

element = elements[0]
if element["versionName"] != version or element["versionCode"] != build:
    raise ValueError("APK version mismatch with app.json")

apk = release / element["outputFile"]
if apk.parent != release or not apk.is_file() or apk.suffix != ".apk":
    raise ValueError(f"Invalid APK output: {apk}")
if set(release.glob("*.apk")) != {apk}:
    raise ValueError("Unexpected extra APK files in release output directory")

with zipfile.ZipFile(apk) as archive:
    native_abis = {
        name.split("/")[1]
        for name in archive.namelist()
        if name.startswith("lib/") and name.endswith(".so")
    }
if native_abis != expected_abis:
    raise ValueError(
        f"Universal ARM APK native ABIs mismatch: expected {sorted(expected_abis)}, got {sorted(native_abis)}"
    )

sdk = Path(os.environ["ANDROID_HOME"])
tool_dirs = [p for p in (sdk / "build-tools").iterdir() if re.fullmatch(r"\d+\.\d+\.\d+", p.name)]
build_tools = max(tool_dirs, key=lambda p: tuple(map(int, p.name.split("."))))
print(f"Android APK verification Build Tools: {build_tools.name}")

aapt = shutil.which("aapt", path=str(build_tools)) or str(build_tools / "aapt")
badging = subprocess.check_output([aapt, "dump", "badging", str(apk)], text=True, encoding="utf-8")
package_line = next(line for line in badging.splitlines() if line.startswith("package:"))
attributes = dict(re.findall(r"(\w+)='([^']*)'", package_line))
if (attributes.get("name"), attributes.get("versionName"), attributes.get("versionCode")) != (
    config["android"]["package"],
    version,
    str(build),
):
    raise ValueError("APK manifest metadata mismatch with app.json")

apksigner = shutil.which("apksigner", path=str(build_tools)) or str(build_tools / "apksigner")
verify_output = subprocess.check_output(
    [apksigner, "verify", "--verbose", "--print-certs", str(apk)],
    text=True,
    encoding="utf-8",
)
signing = verify_android_signing(verify_output, "release", expected_certificate_sha256)

output = Path("build/android-universal-apk")
if output.exists():
    shutil.rmtree(output)
output.mkdir(parents=True, exist_ok=True)

apk_name = f"rRanker-v{version}-arm-universal.apk"
dest_apk = output / apk_name
shutil.copy2(apk, dest_apk)
apk_sha256 = hashlib.sha256(dest_apk.read_bytes()).hexdigest()

mapping = Path("android/app/build/outputs/mapping/release/mapping.txt")
if mapping.is_file():
    shutil.copy2(mapping, output / "mapping.txt")

evidence = {
    "sourceSha": os.environ.get("BUILD_SOURCE_COMMIT", ""),
    "optimizationMode": os.environ.get("ANDROID_OPTIMIZATION_MODE", "A"),
    "package": config["android"]["package"],
    "version": version,
    "versionCode": build,
    "abis": sorted(native_abis),
    "signingMode": signing["signingMode"],
    "signingDescription": signing["description"],
    "certificateSha256": signing["certificateSha256"],
    "expectedCertificateSha256": signing["expectedCertificateSha256"],
    "apk": {
        "file": apk_name,
        "bytes": dest_apk.stat().st_size,
        "sha256": apk_sha256,
    },
}
(output / "verification.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
(output / "SHA256SUMS.txt").write_text(f"{apk_sha256}  {apk_name}\n", encoding="utf-8")
print(f"Verified universal ARM APK: {apk_name} ({dest_apk.stat().st_size} bytes, SHA-256: {apk_sha256})")

if github_output := os.environ.get("GITHUB_OUTPUT"):
    with open(github_output, "a", encoding="utf-8") as stream:
        stream.write(f"apk_name={apk_name}\n")
        stream.write(f"apk_path=apps/mobile/build/android-universal-apk/{apk_name}\n")
        stream.write(f"apk_sha256={apk_sha256}\n")
        stream.write(f"artifact_name=rRanker-{version}({build})-android-arm-universal\n")
        stream.write(f"version={version}\n")
        stream.write(f"version_code={build}\n")
        stream.write(f"certificate_sha256={signing['certificateSha256']}\n")

if step_summary := os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(step_summary, "a", encoding="utf-8") as stream:
        stream.write("## Android ARM Universal APK\n\n")
        stream.write(f"- 文件：`{apk_name}`（`{dest_apk.stat().st_size}` bytes）\n")
        stream.write(f"- 包含 ABI：`armeabi-v7a`, `arm64-v8a`\n")
        stream.write(f"- APK SHA-256：`{apk_sha256}`\n")
        stream.write(f"- 签名校验：{signing['description']}\n")
