"""Build a local test APK with JDK 17+, Android platform 34 and build-tools 34.0.0."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True)


def build(sdk, version):
    tools = sdk / "build-tools" / version
    api = sdk / "platforms/android-34/android.jar"
    if not api.is_file() or not tools.is_dir():
        raise SystemExit("Install platforms;android-34 and build-tools;" + version)

    def tool(name):
        suffix = ".bat" if name in ("apksigner", "d8") else ".exe"
        return tools / (name + suffix if os.name == "nt" else name)

    target = HERE / "out"
    target.mkdir(exist_ok=True)
    apk = target / "MonitorDual.apk"
    key = target / "local-test.p12"
    with tempfile.TemporaryDirectory(dir=target) as d:
        work = Path(d)
        classes = work / "classes"
        classes.mkdir()
        run("javac", "-encoding", "UTF-8", "--release", "8", "-classpath", api, "-d", classes,
            HERE / "Trial.java", HERE / "Probe.java", HERE / "OverlayProbe.java")
        run(tool("d8"), "--lib", api, "--min-api", "26", "--output", work,
            *sorted(classes.rglob("*.class")))
        raw = work / "raw.apk"
        run(tool("aapt2"), "link", "-I", api, "--manifest", HERE / "AndroidManifest.xml", "-o", raw)
        with zipfile.ZipFile(raw, "a", compression=zipfile.ZIP_DEFLATED) as z:
            z.write(work / "classes.dex", "classes.dex")
        aligned = work / "aligned.apk"
        run(tool("zipalign"), "-f", "4", raw, aligned)
        if not key.exists():
            run("keytool", "-genkeypair", "-keystore", key, "-storetype", "PKCS12",
                "-storepass", "android", "-keypass", "android", "-alias", "monitor-test",
                "-keyalg", "RSA", "-keysize", "2048", "-validity", "3650",
                "-dname", "CN=Monitor Local Test")
        run(tool("apksigner"), "sign", "--ks", key, "--ks-pass", "pass:android",
            "--out", apk, aligned)
        run(tool("apksigner"), "verify", "--verbose", apk)
    print(apk)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sdk", default=os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT"))
    p.add_argument("--version", default="34.0.0")
    args = p.parse_args()
    if not args.sdk:
        p.error("set ANDROID_HOME or supply --sdk")
    build(Path(args.sdk).resolve(), args.version)
