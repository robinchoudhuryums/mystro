#!/usr/bin/env bash
# Runs the browser checks (scripts/check_*.js) against the real app, one after another.
#
#   scripts/run_checks.sh                  all five
#   scripts/run_checks.sh master rest      only these
#   SHOTS=folder scripts/run_checks.sh     keep the screenshots and the app's logs there
#   STEM_MODELS=folder scripts/run_checks.sh   keep the stem model there (see below)
#
# Each check gets a data folder and a state folder of its own, generated audio, and an app
# started on a free port and stopped afterwards, so nothing here touches ~/MasterBench.
# Ends with status 1 when a check fails.
#
# Needs uv, Node, curl, the front end's packages (cd web && npm ci) and Playwright's
# Chromium (cd web && npx playwright install chromium). CI runs it as "Browser checks".
#
# The vocal_stems check also separates a bounce with the real model, where one is to be had:
# in the folder STEM_MODELS names (the first run downloads the model into it, about 70 MB;
# CI caches that folder), or else as a copy of the one this machine has already downloaded.
# With neither, that part is passed over with a SKIP line: a check downloads nothing unasked.
#
# A new check gets a name in ALL and its lines in `prepare` and `browse`.

set -u
cd "$(dirname "$0")/.."

ALL=(app master screens vocal_stems rest)
names=("$@")
[ ${#names[@]} -eq 0 ] && names=("${ALL[@]}")
for name in "${names[@]}"; do
  if [[ " ${ALL[*]} " != *" $name "* ]]; then
    echo "no check is called $name; there are: ${ALL[*]}" >&2
    exit 2
  fi
done

# The checks ask for "playwright"; the version the front end pins is the one they get.
export NODE_PATH="$PWD/web/node_modules${NODE_PATH:+:$NODE_PATH}"
if ! node -e 'require("playwright")' 2>/dev/null; then
  echo "Playwright is not installed: cd web && npm ci && npx playwright install chromium" >&2
  exit 2
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/masterbench-checks.XXXXXX")
shots=${SHOTS:-$work/shots}
mkdir -p "$shots"
shots=$(cd "$shots" && pwd)
fx=$work/fx
app=
separate=0

stop_app() {
  if [ -n "$app" ]; then
    kill "$app" 2>/dev/null
    wait "$app" 2>/dev/null
    app=
  fi
}
finish() {
  stop_app
  # Kept when it holds the screenshots and logs nobody named another place for.
  [ "$shots" = "$work/shots" ] || rm -rf "$work"
}
trap finish EXIT

bench() { uv run masterbench "$@"; }

# Where this machine keeps its stem models, and the file the default model is. Asked before
# any check moves the state folder to one of its own.
own_models=
model_file=
{
  read -r own_models
  read -r model_file
} < <(uv run python -c 'from masterbench.stems import separate as s; print(s.models_dir()); print(s.MODELS[s.DEFAULT_MODEL].filename)' 2>/dev/null)

# Puts the stem model where the app of a check looks for it. Status 1 when there is none.
stem_model() {
  local folder=$MASTERBENCH_STATE/models
  if [ -n "${STEM_MODELS:-}" ]; then
    mkdir -p "$STEM_MODELS" "$MASTERBENCH_STATE"
    ln -s "$(cd "$STEM_MODELS" && pwd)" "$folder"
  elif [ -n "$model_file" ] && [ -f "$own_models/$model_file" ]; then
    # A copy, so that nothing a check does reaches the real folder. The model needs the
    # lists that were downloaded with it.
    mkdir -p "$folder"
    cp "$own_models/$model_file" "$own_models"/*.json "$folder"/
  else
    return 1
  fi
}

free_port() {
  uv run python -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

# What a check's header asks for before the app is started.
prepare() {
  local reference=(ref add "$fx/reference.wav" --genre hip-hop)
  case $1 in
    app) ;;
    master)
      bench "${reference[@]}" && bench ref add "$fx/extra/bright reference.wav" --genre hip-hop &&
        bench analyze "$fx/clipped.wav" --title loop --genre hip-hop
      ;;
    screens)
      bench "${reference[@]}" &&
        bench master "$fx/loop.wav" --genre hip-hop &&
        bench master "$fx/loop.wav" --genre hip-hop --lufs -10
      ;;
    *) bench "${reference[@]}" ;;
  esac
}

browse() {
  local base=$2
  case $1 in
    app) node scripts/check_app.js "$base" "$shots" ;;
    master) node scripts/check_master.js "$base" "$fx/loop.wav" "$shots" ;;
    screens) node scripts/check_screens.js "$base" "$shots" ;;
    vocal_stems)
      SEPARATE=$separate node scripts/check_vocal_stems.js "$base" "$fx/vocal.wav" \
        "$fx/extra/stems" "$shots"
      ;;
    rest)
      node scripts/check_rest.js "$base" "$fx/extra/bright reference.wav" "$fx/loop.wav" \
        "$fx/extra/fast loop.wav" "$shots"
      ;;
  esac
}

one() {
  local name=$1 log=$shots/$1.server.log port base
  export MASTERBENCH_HOME=$work/$name/data MASTERBENCH_STATE=$work/$name/state
  mkdir -p "$MASTERBENCH_HOME"
  separate=0
  if [ "$name" = vocal_stems ] && stem_model; then separate=1; fi
  if ! prepare "$name" >"$shots/$name.prepare.log" 2>&1; then
    echo "FAIL  $name: its files could not be prepared"
    tail -n 20 "$shots/$name.prepare.log"
    return 1
  fi
  port=$(free_port)
  base=http://127.0.0.1:$port
  # Not through bench: the process to stop afterwards is uv's own, which passes the signal on.
  uv run masterbench ui --no-browser --port "$port" >"$log" 2>&1 &
  app=$!
  # The first start may build the front end, which takes a minute.
  for _ in $(seq 1 180); do
    curl -s -o /dev/null "$base/api/system" && break
    if ! kill -0 "$app" 2>/dev/null; then break; fi
    sleep 1
  done
  if ! curl -s -o /dev/null "$base/api/system"; then
    echo "FAIL  $name: the app did not start"
    tail -n 20 "$log"
    stop_app
    return 1
  fi
  browse "$name" "$base"
  local status=$?
  stop_app
  if [ $status -ne 0 ]; then
    echo "The app's last lines ($log):"
    tail -n 20 "$log"
  fi
  return $status
}

if ! bench fixtures "$fx" --extra >"$shots/fixtures.log" 2>&1; then
  echo "the test audio could not be generated:" >&2
  cat "$shots/fixtures.log" >&2
  exit 1
fi

# What a new install is told to do first: on a machine that never analyzed anything, the
# first analysis compiles its routines, and no check should be the one that waits for that.
export MASTERBENCH_HOME=$work/first/data MASTERBENCH_STATE=$work/first/state
mkdir -p "$MASTERBENCH_HOME"
if ! bench doctor --only analysis >"$shots/doctor.log" 2>&1; then
  echo "a first analysis failed:" >&2
  cat "$shots/doctor.log" >&2
  exit 1
fi

failed=()
for name in "${names[@]}"; do
  echo "== $name"
  started=$SECONDS
  one "$name" || failed+=("$name")
  echo "== $name took $((SECONDS - started)) s"
done

if [ ${#failed[@]} -gt 0 ]; then
  echo "FAILED: ${failed[*]} (screenshots and logs in $shots)"
  exit 1
fi
echo "All of ${names[*]} passed in $SECONDS s."
