#!/usr/bin/env Rscript
# Command line for the R version (same options as `python -m eoo_aoo`):
#   Rscript r/run_eoo_aoo.R init-config config.toml
#   Rscript r/run_eoo_aoo.R run -c config.toml
#   Rscript r/run_eoo_aoo.R run -i data/ -o results_r --min-year 1990 --max-uncertainty-m 2000

script_dir <- local({
  f <- sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE))
  if (length(f)) dirname(normalizePath(f)) else "r"
})
source(file.path(script_dir, "eoo_aoo.R"))

usage <- function() {
  cat("Usage:\n",
      "  Rscript r/run_eoo_aoo.R init-config [config.toml]\n",
      "  Rscript r/run_eoo_aoo.R run [-c config.toml] [-i FILE_OR_FOLDER ...] [-o OUTPUT_DIR]\n",
      "      [--min-year YEAR] [--max-uncertainty-m METRES] [--target-crs CRS]\n",
      "      [--basemap none|osm|opentopomap|esri_imagery|carto_light] [--basemap-zoom Z] [--no-maps] [--no-spatial]\n")
  quit(status = 2)
}

args <- commandArgs(trailingOnly = TRUE)
if (!length(args) || args[1] %in% c("-h", "--help")) usage()
command <- args[1]; args <- args[-1]

if (command == "init-config") {
  path <- if (length(args)) args[1] else "config.toml"
  write_example_config(path)
  cat("Wrote ", path, ". Edit it, then: Rscript r/run_eoo_aoo.R run -c ", path, "\n", sep = "")
  quit(status = 0)
}
if (command != "run") usage()

opt <- list(config = NULL, input = NULL, output_dir = NULL, min_year = NULL,
            max_uncertainty_m = NULL, target_crs = NULL, write_maps = NULL, write_spatial = NULL,
            basemap = NULL, basemap_zoom = NULL)
k <- 1
while (k <= length(args)) {
  a <- args[k]
  value <- function() { if (k + 1 > length(args)) usage(); args[k + 1] }
  if (a %in% c("-c", "--config")) { opt$config <- value(); k <- k + 2 }
  else if (a %in% c("-o", "--output-dir")) { opt$output_dir <- value(); k <- k + 2 }
  else if (a == "--min-year") { opt$min_year <- as.integer(value()); k <- k + 2 }
  else if (a == "--max-uncertainty-m") { opt$max_uncertainty_m <- as.numeric(value()); k <- k + 2 }
  else if (a == "--target-crs") { opt$target_crs <- value(); k <- k + 2 }
  else if (a == "--basemap") { opt$basemap <- value(); k <- k + 2 }
  else if (a == "--basemap-zoom") { opt$basemap_zoom <- as.integer(value()); k <- k + 2 }
  else if (a == "--no-maps") { opt$write_maps <- FALSE; k <- k + 1 }
  else if (a == "--no-spatial") { opt$write_spatial <- FALSE; k <- k + 1 }
  else if (a %in% c("-i", "--input")) {
    vals <- character(0); k <- k + 1
    while (k <= length(args) && !startsWith(args[k], "-")) { vals <- c(vals, args[k]); k <- k + 1 }
    if (!length(vals)) usage()
    opt$input <- vals
  } else { cat("Unknown option:", a, "\n"); usage() }
}

s <- load_settings(opt$config, opt[setdiff(names(opt), "config")])
results <- run_eoo_aoo(s)
if (nrow(results)) {
  cat("\n")
  print(results[, c("species", "n_records", "eoo_km2", "aoo_km2", "B1_eoo_category", "B2_aoo_category")],
        row.names = FALSE)
}
cat("\nOutputs in ", s$output_dir, ". B1/B2 show range thresholds only: Criterion B also needs ",
    "two of (a) locations/fragmentation, (b) continuing decline, (c) extreme fluctuations.\n", sep = "")
