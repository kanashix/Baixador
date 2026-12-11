#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

python - <<'PY'
import gi
import requests

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

assert Gtk.check_version(4, 12, 0) is None, "Baixador requer GTK 4.12 ou mais recente"
PY

mkdir -p .engine

fetch() {
    curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
        -o "$2" "$1"
}

check_sha256() {
    [[ -f "$2" ]] && printf '%s  %s\n' "$1" "$2" | sha256sum --check --status
}

temporary=$(mktemp -d .engine/.download.XXXXXXXX)
trap 'rm -rf -- "$temporary"' EXIT

wheel=gallery_dl-1.32.21-py3-none-any.whl
wheel_digest=f3f3e62bf3863cae6e1635045748c50fc51d52c111ca64b068d618e9334e8811
if ! check_sha256 "$wheel_digest" ".engine/$wheel"; then
    fetch "https://files.pythonhosted.org/packages/80/e3/889fb3ac6dabd28ff432763e0414ddb7d0d6a3b38df88d6e602e185548c8/$wheel" "$temporary/$wheel"
    check_sha256 "$wheel_digest" "$temporary/$wheel"
    mv -f -- "$temporary/$wheel" ".engine/$wheel"
fi

mega_release=megatools-1.12.2.20261116
mega_binary=megatools-1.12.2-system
if [[ ! -x ".engine/$mega_binary" ]]; then
    if ! command -v cc >/dev/null || ! command -v pkg-config >/dev/null ||
        ! pkg-config --exists 'gio-2.0 >= 2.68' 'libcurl >= 7.85' 'openssl >= 3.0'; then
        printf '%s\n' "Para preparar o MEGA, instale o compilador C, pkg-config e os arquivos de desenvolvimento de GLib, libcurl e OpenSSL." >&2
        exit 1
    fi

    fetch "https://xff.cz/megatools/builds/$mega_release.tar.gz" "$temporary/mega.tar.gz"
    check_sha256 2c8cfbb41eabf1ffac92f08f5b3aecb361bcfb9c02ac258769fb5e3ba2f15b84 "$temporary/mega.tar.gz"
    tar -xzf "$temporary/mega.tar.gz" -C "$temporary"
    source_dir="$temporary/$mega_release"
    printf '%s\n' '#define VERSION "1.12.2"' > "$temporary/config.h"

    read -r -a cflags <<< "$(pkg-config --cflags gio-2.0 libcurl openssl)"
    read -r -a libs <<< "$(pkg-config --libs gio-2.0 libcurl openssl)"
    cc -std=gnu99 -O2 -Wno-pointer-sign -DGLIB_VERSION_MIN_REQUIRED=GLIB_VERSION_2_68 \
        -DGLIB_VERSION_MAX_ALLOWED=GLIB_VERSION_2_68 -DOPENSSL_API_COMPAT=30000 -DOPENSSL_NO_DEPRECATED \
        -I"$source_dir" -I"$source_dir/lib" -I"$source_dir/tools" -I"$temporary" "${cflags[@]}" \
        "$source_dir"/lib/{sjson.gen,http,crypto,keys,mega,tools}.c \
        "$source_dir"/tools/{df,dl,get,ls,test,export,mkdir,put,reg,rm,copy,2fa,passwd,shell}.c \
        -o "$temporary/$mega_binary" -pthread "${libs[@]}"
    mv -f -- "$temporary/$mega_binary" ".engine/$mega_binary"
fi
