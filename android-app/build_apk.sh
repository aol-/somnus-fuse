#!/usr/bin/env bash
set -euo pipefail

# Zero-sudo portable build & sign pipeline for Somnus Fuse Android APK
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VERSION="${SOMNUS_VERSION:-1.9.0}"

SDK_ROOT="${ANDROID_SDK_ROOT:-${HOME}/.cache/froggy-android-sdk}"
JDK_DIR="${SDK_ROOT}/jdk17"
BUILD_DIR="${SCRIPT_DIR}/build"
DIST_DIR="${REPO_DIR}/dist"
OUT_APK="${DIST_DIR}/somnus-fuse-v${VERSION}.apk"

KEYSTORE_DIR="${HOME}/.config/somnus-fuse"
KEYSTORE_PATH="${KEYSTORE_DIR}/release.jks"
KEYPASS_PATH="${KEYSTORE_DIR}/keystore.pass"
KEY_ALIAS="somnus_release"

mkdir -p "${SDK_ROOT}" "${BUILD_DIR}" "${DIST_DIR}"

if [ -x "${JDK_DIR}/bin/javac" ]; then
    export JAVA_HOME="${JDK_DIR}"
elif command -v javac >/dev/null 2>&1 && javac -version 2>&1 | grep -qE "javac (17|21)\."; then
    export JAVA_HOME="$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")"
else
    TMP_JDK_TAR="${SDK_ROOT}/temurin17.tar.gz"
    curl -fsSL -o "${TMP_JDK_TAR}" \
        "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
    rm -rf "${JDK_DIR}"
    mkdir -p "${JDK_DIR}"
    tar -xzf "${TMP_JDK_TAR}" -C "${JDK_DIR}" --strip-components=1
    rm -f "${TMP_JDK_TAR}"
    export JAVA_HOME="${JDK_DIR}"
fi
export PATH="${JAVA_HOME}/bin:${PATH}"

export ANDROID_SDK_ROOT="${SDK_ROOT}"
export ANDROID_HOME="${SDK_ROOT}"
ANDROID_JAR="${SDK_ROOT}/platforms/android-34/android.jar"
BUILD_TOOLS="${SDK_ROOT}/build-tools/34.0.0"

AAPT2="${BUILD_TOOLS}/aapt2"
D8="${BUILD_TOOLS}/d8"
ZIPALIGN="${BUILD_TOOLS}/zipalign"
APKSIGNER="${BUILD_TOOLS}/apksigner"

rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}/test-classes" "${BUILD_DIR}/gen" "${BUILD_DIR}/obj" "${BUILD_DIR}/res-flat" "${BUILD_DIR}/dex"

echo "=== [1/4] Running Pure-JVM SomnusSelfTest ==="
javac --release 11 \
    -d "${BUILD_DIR}/test-classes" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/SomnusCore.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/SomnusSelfTest.java"
java -cp "${BUILD_DIR}/test-classes" com.yuup.somnusfuse.SomnusSelfTest

echo "=== [2/4] Compiling Android Resources & Java -> DEX (min-api 30) ==="
"${AAPT2}" compile --dir "${SCRIPT_DIR}/res" -o "${BUILD_DIR}/res-flat/resources.zip"

"${AAPT2}" link \
    -o "${BUILD_DIR}/unaligned.apk" \
    -I "${ANDROID_JAR}" \
    --manifest "${SCRIPT_DIR}/AndroidManifest.xml" \
    --java "${BUILD_DIR}/gen" \
    --min-sdk-version 30 \
    --target-sdk-version 34 \
    --version-code 10700 \
    --version-name "${VERSION}" \
    "${BUILD_DIR}/res-flat/resources.zip"

javac --release 11 \
    -classpath "${ANDROID_JAR}" \
    -d "${BUILD_DIR}/obj" \
    "${BUILD_DIR}/gen/com/yuup/somnusfuse/R.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/SomnusCore.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/SomnusStore.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/BedsideEpochSampler.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/BedtimeScheduler.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/BedtimeAlarmReceiver.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/SomnusSensorService.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/BootReceiver.java" \
    "${SCRIPT_DIR}/src/com/yuup/somnusfuse/MainActivity.java"

CLASS_FILES=()
while IFS= read -r -d '' f; do
    CLASS_FILES+=("$f")
done < <(find "${BUILD_DIR}/obj" -name '*.class' -print0)

"${D8}" --release --min-api 30 --lib "${ANDROID_JAR}" --output "${BUILD_DIR}/dex" "${CLASS_FILES[@]}"

python3 - "${BUILD_DIR}/unaligned.apk" "${BUILD_DIR}/dex/classes.dex" <<'PY'
import sys, zipfile
apk_path, dex_path = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(apk_path, "a", compression=zipfile.ZIP_STORED) as zf:
    zf.write(dex_path, arcname="classes.dex")
PY

echo "=== [3/4] Aligning & Signing APK ==="
"${ZIPALIGN}" -p -f 4 "${BUILD_DIR}/unaligned.apk" "${BUILD_DIR}/aligned.apk"

mkdir -p "${KEYSTORE_DIR}"
chmod 700 "${KEYSTORE_DIR}"
if [ ! -f "${KEYSTORE_PATH}" ] || [ ! -f "${KEYPASS_PATH}" ]; then
    umask 077
    python3 -c 'import secrets; print(secrets.token_urlsafe(24))' > "${KEYPASS_PATH}"
    chmod 600 "${KEYPASS_PATH}"
    KS_PASS="$(cat "${KEYPASS_PATH}")"
    keytool -genkeypair \
        -keystore "${KEYSTORE_PATH}" \
        -storetype PKCS12 \
        -storepass "${KS_PASS}" \
        -keypass "${KS_PASS}" \
        -alias "${KEY_ALIAS}" \
        -keyalg RSA \
        -keysize 2048 \
        -validity 10000 \
        -dname "CN=YUUP Labs, OU=Somnus Fuse, O=YUUP Labs, L=Internet, S=NA, C=US"
    chmod 600 "${KEYSTORE_PATH}"
fi

SOMNUS_KS_PASS="$(cat "${KEYPASS_PATH}")" \
"${APKSIGNER}" sign \
    --ks "${KEYSTORE_PATH}" \
    --ks-key-alias "${KEY_ALIAS}" \
    --ks-pass "env:SOMNUS_KS_PASS" \
    --key-pass "env:SOMNUS_KS_PASS" \
    --v1-signing-enabled true \
    --v2-signing-enabled true \
    --v3-signing-enabled true \
    --v4-signing-enabled false \
    --out "${OUT_APK}" \
    "${BUILD_DIR}/aligned.apk"
chmod 644 "${OUT_APK}"

echo "=== [4/4] Verifying Signed APK ==="
"${APKSIGNER}" verify --verbose "${OUT_APK}"
ls -lh "${OUT_APK}"
