#!/usr/bin/env Rscript
args = commandArgs(trailingOnly = TRUE)
options(rgl.useNULL = TRUE)
stopifnot(length(args) == 2)
lock = jsonlite::fromJSON(args[1])
stopifnot(as.character(getRversion()) == lock$r)
stopifnot(R.version$arch == 'aarch64')
# These are prebuilt R-universe packages, already verified by download_runtime.py.
# Extract the complete mutually dependent set before testing namespace loading.
target = .libPaths()[1]
for (i in seq_len(nrow(lock$packages))) {
  filename = lock$packages$filename[i]
  stopifnot(digest::digest(file = file.path(args[2], filename), algo = 'sha256') == lock$packages$sha256[i])
  untar(file.path(args[2], filename), exdir = target)
}
for (i in seq_len(nrow(lock$packages))) {
  package = lock$packages$package[i]
  stopifnot(packageDescription(package)$Version == lock$packages$version[i])
  loadNamespace(package)
}
cat('Locked renderer packages loaded successfully\n')
