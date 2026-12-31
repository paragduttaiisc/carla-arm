#!/usr/bin/env bash
# Build the CARLA 0.9.15 Python client (the "carla" module) as a wheel for aarch64 Linux.
#
#   conda activate carla-arm        # see README.md
#   ./build_client.sh               # all stages, or one of: deps | libcarla | wheel
#
# Dependency versions are the ones in CARLA 0.9.15's Util/BuildTools/Setup.sh.
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
: "${CONDA_PREFIX:?activate the conda env first}"
WORK=${CARLA_ARM_WORK:-$HOME/carla-arm/client}
JOBS=${JOBS:-$(nproc)}
SRC=$WORK/src DEPS=$WORK/deps LOG=$WORK/log
CARLA=$SRC/carla
mkdir -p "$SRC" "$DEPS" "$LOG"
[ "$(uname -m)" = aarch64 ] || { echo "On x86_64 use 'pip install carla==0.9.15'." >&2; exit 1; }

unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS CMAKE_ARGS
export CXXFLAGS="-fPIC -w -isystem $CONDA_PREFIX/include" CFLAGS="-fPIC -w -isystem $CONDA_PREFIX/include"
export LDFLAGS="-L$CONDA_PREFIX/lib -Wl,-rpath,$CONDA_PREFIX/lib"
export CMAKE_PREFIX_PATH=$CONDA_PREFIX CMAKE_GENERATOR=Ninja GIT_LFS_SKIP_SMUDGE=1 GIT_TERMINAL_PROMPT=0

tarball() { [ -d "$SRC/$1" ] || { mkdir -p "$SRC/$1"; curl -sfL "$2" | tar xz --strip-components=1 -C "$SRC/$1"; }; }
repo() { [ -d "$SRC/$1/.git" ] || git -c advice.detachedHead=false clone -q --depth 1 -b "$3" "$2" "$SRC/$1"; }
cm() { # name source-dir cmake-args...
  local name=$1 dir=$2; shift 2
  cmake -S "$dir" -B "$SRC/$name/build-arm" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$DEPS" \
    -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_CXX_STANDARD=14 -DBUILD_SHARED_LIBS=OFF "$@"
  cmake --build "$SRC/$name/build-arm" -j "$JOBS"
  cmake --install "$SRC/$name/build-arm"
}

boost() {
  tarball boost https://archives.boost.io/release/1.80.0/source/boost_1_80_0.tar.gz
  cd "$SRC/boost"
  ./bootstrap.sh --with-toolset=gcc --with-python="$CONDA_PREFIX/bin/python" --with-libraries=python,filesystem,system
  local v; v=$(python -c 'import sys; print("%d.%d" % sys.version_info[:2])')
  echo "using gcc : : $CXX ;" > user.jam
  echo "using python : $v : $CONDA_PREFIX/bin/python : $CONDA_PREFIX/include/python$v ;" >> user.jam
  ./b2 --user-config=user.jam -j "$JOBS" -d0 link=static variant=release cxxflags="-fPIC -std=c++14 -w -DBOOST_ERROR_CODE_HEADER_ONLY" \
    --prefix="$DEPS" install
}
rpclib() { repo rpclib https://github.com/carla-simulator/rpclib v2.2.1_c5; cm rpclib "$SRC/rpclib"; }
recast() {
  repo recast https://github.com/carla-simulator/recastnavigation carla
  cm recast "$SRC/recast" -DRECASTNAVIGATION_DEMO=False -DRECASTNAVIGATION_TEST=False
}
xerces() {
  tarball xerces https://archive.apache.org/dist/xerces/c/3/sources/xerces-c-3.2.3.tar.gz
  sed -i -E '/add_subdirectory\((doc|tests|samples)\)/d' "$SRC/xerces/CMakeLists.txt"
  cm xerces "$SRC/xerces" -Dtranscoder=gnuiconv -Dnetwork=OFF
}
proj() {
  tarball sqlite https://www.sqlite.org/2021/sqlite-autoconf-3340100.tar.gz
  (cd "$SRC/sqlite" && ./configure --build=aarch64-unknown-linux-gnu --prefix="$DEPS" --disable-shared && make -j "$JOBS" install)
  tarball proj https://download.osgeo.org/proj/proj-7.2.1.tar.gz
  cm proj "$SRC/proj" -DSQLITE3_INCLUDE_DIR="$DEPS/include" -DSQLITE3_LIBRARY="$DEPS/lib/libsqlite3.a" -DEXE_SQLITE3="$DEPS/bin/sqlite3" \
    -DENABLE_TIFF=OFF -DENABLE_CURL=OFF -DBUILD_PROJSYNC=OFF -DBUILD_PROJINFO=OFF -DBUILD_CCT=OFF -DBUILD_CS2CS=OFF \
    -DBUILD_GEOD=OFF -DBUILD_GIE=OFF -DBUILD_PROJ=OFF -DBUILD_TESTING=OFF
}
carla_source() {
  if [ ! -d "$CARLA/.git" ]; then # only the client folders; the whole repository is over 1 GB
    git -c advice.detachedHead=false clone -q --depth 1 -b 0.9.15 --filter=blob:none --sparse https://github.com/carla-simulator/carla "$CARLA"
    git -C "$CARLA" sparse-checkout set LibCarla PythonAPI/carla
  fi
  git -C "$CARLA" checkout -q -- PythonAPI/carla LibCarla
  if [ -s "$HERE/patches/carla-0.9.15-client-aarch64.patch" ]; then
    git -C "$CARLA" apply --whitespace=nowarn "$HERE/patches/carla-0.9.15-client-aarch64.patch"
  fi
}
osm2odr() { # after xerces and proj
  if [ ! -d "$SRC/osm2odr/.git" ]; then
    git init -q "$SRC/osm2odr"
    git -C "$SRC/osm2odr" fetch -q --depth 1 https://github.com/carla-simulator/sumo 1835e1e9538d0778971acc8b19b111834aae7261
    git -C "$SRC/osm2odr" checkout -q --detach FETCH_HEAD
  fi
  cm osm2odr "$SRC/osm2odr" -DPROJ_INCLUDE_DIR="$DEPS/include" -DPROJ_LIBRARY="$DEPS/lib/libproj.a" \
    -DXercesC_INCLUDE_DIR="$DEPS/include" -DXercesC_LIBRARY="$DEPS/lib/libxerces-c.a"
}

PIDS=() NAMES=()
bg() { [ -e "$WORK/$1.done" ] && return; ("$1" && touch "$WORK/$1.done") >"$LOG/$1.log" 2>&1 & PIDS+=($!); NAMES+=("$1"); }
join() {
  local bad=0
  for i in "${!PIDS[@]}"; do
    if wait "${PIDS[$i]}"; then echo "ok   ${NAMES[$i]}"; else echo "FAIL ${NAMES[$i]} (see $LOG/${NAMES[$i]}.log)"; bad=1; fi
  done
  PIDS=() NAMES=(); return $bad
}
deps() { bg boost; bg rpclib; bg recast; bg xerces; bg proj; bg carla_source; join; bg osm2odr; join; }
libcarla() {
  { cmake -S "$CARLA/LibCarla/cmake" -B "$WORK/libcarla-build" -DCMAKE_BUILD_TYPE=Client -DCARLA_VERSION=0.9.15 \
      -DLIBCARLA_BUILD_DEBUG=OFF -DLIBCARLA_BUILD_RELEASE=ON -DLIBCARLA_BUILD_TEST=OFF \
      -DCMAKE_CXX_FLAGS="$CXXFLAGS -std=c++14 -pthread -O2 -DNDEBUG -fwrapv -fno-strict-aliasing -DBOOST_ERROR_CODE_HEADER_ONLY -DLIBCARLA_IMAGE_WITH_PNG_SUPPORT=true" \
      -DBOOST_INCLUDE_PATH="$DEPS/include" -DRPCLIB_INCLUDE_PATH="$DEPS/include" -DRECAST_INCLUDE_PATH="$DEPS/include" \
      -DRECAST_LIB_PATH="$DEPS/lib" -DRPCLIB_LIB_PATH="$DEPS/lib" -DBOOST_LIB_PATH="$DEPS/lib" \
      -DLIBPNG_INCLUDE_PATH="$CONDA_PREFIX/include" -DLIBPNG_LIB_PATH="$DEPS/lib"
    cmake --build "$WORK/libcarla-build" -j "$JOBS"; } >"$LOG/libcarla.log" 2>&1 || { echo "FAIL libcarla (see $LOG/libcarla.log)"; exit 1; }
  cp "$WORK/libcarla-build/client/libcarla_client.a" "$DEPS/lib/"; echo "ok   libcarla"
}
wheel() {
  carla_source # re-apply the current patch
  cd "$CARLA/PythonAPI/carla"
  CARLA_ARM_DEPS=$DEPS CARLA_ARM_LIBCARLA=$CARLA/LibCarla/source python setup.py -q build_ext --force bdist_wheel --dist-dir "$WORK/dist" >"$LOG/wheel.log" 2>&1 \
    || { echo "FAIL wheel (see $LOG/wheel.log)"; exit 1; }
  ls "$WORK"/dist/*.whl
}
case ${1:-all} in
  all) deps; libcarla; wheel ;;
  deps|libcarla|wheel) "$1" ;;
  *) echo "unknown stage $1" >&2; exit 2 ;;
esac
