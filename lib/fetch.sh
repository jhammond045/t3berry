#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
micro=org/microemu
fetch() {
    local remote=$1 file=$2 expected=$3
    if [[ ! -s $file ]]; then
        curl -fsSL --retry 2 "https://repo1.maven.org/maven2/$remote" -o "$file"
    fi
    if [[ $(shasum -a 256 "$file" | cut -d' ' -f1) != "$expected" ]]; then
        echo "Unexpected SHA256 for $file" >&2
        exit 1
    fi
}
fetch "$micro/cldcapi11/2.0.4/cldcapi11-2.0.4.jar" cldcapi11.jar f86f41bfb4097e4bd9cdfeca528960f6977cbda0f5785342adef9909a6a3baef
fetch "$micro/midpapi20/2.0.4/midpapi20-2.0.4.jar" midpapi20.jar b7f6ed5e0344c7000643ecc114e6edff3587e8e77face546af0e12ffd6dbe826
fetch "$micro/microemulator/2.0.4/microemulator-2.0.4.jar" microemulator.jar dbd5f3eb8365d3e839d6a203149e0e3776fc1a0585e16ac1fc23f76c9fcae1c6
fetch "$micro/microemu-jsr-135/2.0.4/microemu-jsr-135-2.0.4.jar" microemu-jsr-135.jar 9de8726d16d559da98bd36b30e83c992ced946200e80d93a9f4c61f71ceda6af
fetch net/sf/proguard/proguard-base/6.2.2/proguard-base-6.2.2.jar proguard.jar 7587a3a415d6aea1946f597f4babe710a245f085bac4dc5e7cda653acfc39b03
for jar in microemulator.jar microemu-jsr-135.jar;do
    unzip -oq "$jar" 'javax/microedition/media/*' -d "$tmp"
done
(cd "$tmp" && zip -q -r mmapi.jar javax)
mv "$tmp/mmapi.jar" mmapi.jar
