# =============================================================================
# eoo_aoo (R version)
# EOO and AOO from species occurrence records for IUCN Red List Criterion B.
#
# This is the R twin of the Python package in ../python. Both versions use the
# same settings file, the same record screening, the same projection (PROJ
# through sf here, pyproj there), the same grid and hull rules, and write the
# same output files with the same columns. tools/compare_results.py checks
# that two runs agree.
#
# Use:  source("r/eoo_aoo.R"); s <- load_settings("config.toml"); run_eoo_aoo(s)
#  or:  Rscript r/run_eoo_aoo.R run -c config.toml
# =============================================================================

EOO_AOO_VERSION <- "1.0.0"

B1_LIMITS <- c(CR = 100, EN = 5000, VU = 20000)   # EOO, km2
B2_LIMITS <- c(CR = 10, EN = 500, VU = 2000)      # AOO, km2
NOT_THREATENED <- "above VU threshold"
LONLAT <- "+proj=longlat +datum=WGS84 +no_defs"

# Basemap names used in config.toml -> maptiles provider (same providers as the Python version)
BASEMAPS <- c(osm = "OpenStreetMap", opentopomap = "OpenTopoMap",
              esri_imagery = "Esri.WorldImagery", carto_light = "CartoDB.Positron")
.eoo_state <- new.env()
.eoo_state$basemap_failures <- character(0)

# Missing-value strings pandas recognises, so both versions read files alike
NA_STRINGS <- c("", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan",
                "1.#IND", "1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None",
                "n/a", "nan", "null")

# ---- Settings ----------------------------------------------------------------

default_settings <- function() {
  list(
    input = character(0),
    output_dir = "eoo_aoo_output",
    lon_col = "longitude", lat_col = "latitude", species_col = "species",
    year_col = "year", status_col = "status", uncertainty_col = "uncertainty_m",
    min_year = NULL, max_uncertainty_m = NULL,
    exclude_status = c("introduced", "vagrant", "extinct", "possibly_extinct"),
    min_records = 1L,
    cell_size_m = 2000, grid_shifts = 4L, target_crs = NULL,
    write_maps = TRUE, write_spatial = TRUE,
    basemap = "none", basemap_zoom = NULL, basemap_cache_dir = ".tile_cache"
  )
}

load_settings <- function(config_path = NULL, overrides = list()) {
  s <- default_settings()
  if (!is.null(config_path)) {
    cfg <- unclass(RcppTOML::parseTOML(config_path))
    unknown <- setdiff(names(cfg), names(s))
    if (length(unknown)) stop("Unknown setting(s) in ", config_path, ": ", paste(sort(unknown), collapse = ", "))
    for (k in names(cfg)) s[k] <- list(cfg[[k]])
  }
  for (k in names(overrides)) if (!is.null(overrides[[k]])) s[k] <- list(overrides[[k]])
  s$input <- as.character(unlist(s$input))
  s$exclude_status <- as.character(unlist(s$exclude_status))

  if (!length(s$input)) stop("No input given. Set 'input' in the config or use --input.")
  if (s$cell_size_m <= 0) stop("cell_size_m must be positive.")
  if (s$grid_shifts < 1) stop("grid_shifts must be at least 1.")
  if (!s$basemap %in% c("none", names(BASEMAPS)))
    stop("basemap must be one of none, ", paste(names(BASEMAPS), collapse = ", "), ", not '", s$basemap, "'.")
  if (s$cell_size_m != 2000)
    message("Note: cell_size_m = ", s$cell_size_m, ". IUCN Criterion B uses 2000 m; other sizes ",
            "give AOO values that cannot be compared with the thresholds.")
  s
}

EXAMPLE_CONFIG <- '# EOO / AOO run settings. Paths are relative to where you run the command.

input = ["examples/example_occurrences.csv"]   # files and/or folders of CSVs
output_dir = "eoo_aoo_output"

# Column names in your files
lon_col = "longitude"
lat_col = "latitude"
species_col = "species"        # if a file has no such column, its file name is the species
year_col = "year"
status_col = "status"
uncertainty_col = "uncertainty_m"

# Record filters: delete a line to switch the filter off
# min_year = 1990
# max_uncertainty_m = 2000
exclude_status = ["introduced", "vagrant", "extinct", "possibly_extinct"]
min_records = 1

# Method
cell_size_m = 2000             # IUCN reference scale, do not change for Criterion B
grid_shifts = 4                # 4 x 4 grid origins tried
# target_crs = "EPSG:6933"     # default: equal-area projection centred on each species

# Outputs
write_maps = true
write_spatial = true

# Map background. Needs internet when maps are made; tiles are cached in basemap_cache_dir.
# "none" (default), "osm", "opentopomap", "esri_imagery", "carto_light"
# The credit each provider requires (e.g. "(C) OpenStreetMap contributors") is printed on every map.
basemap = "none"
# basemap_zoom = 10            # default: chosen from the map extent
basemap_cache_dir = ".tile_cache"
'

write_example_config <- function(path = "config.toml") writeLines(EXAMPLE_CONFIG, path, sep = "")

# ---- Reading and screening records ------------------------------------------

list_input_files <- function(inputs) {
  files <- character(0)
  for (item in inputs) {
    if (dir.exists(item)) {
      files <- c(files, sort(list.files(item, pattern = "\\.csv$", full.names = TRUE), method = "radix"))
    } else if (file.exists(item)) {
      files <- c(files, item)
    } else stop("Input not found: ", item)
  }
  if (!length(files)) stop("No CSV files found in the inputs.")
  files
}

read_occurrences <- function(s) {
  frames <- lapply(list_input_files(s$input), function(f) {
    d <- utils::read.csv(f, check.names = FALSE, stringsAsFactors = FALSE,
                         na.strings = NA_STRINGS, colClasses = "character")
    for (col in c(s$lon_col, s$lat_col))
      if (!col %in% names(d)) stop(basename(f), ": column '", col, "' not found. Columns are: ",
                                   paste(names(d), collapse = ", "))
    n <- nrow(d)
    num <- function(col) if (col %in% names(d)) suppressWarnings(as.numeric(d[[col]])) else rep(NA_real_, n)
    data.frame(
      species = if (s$species_col %in% names(d)) trimws(d[[s$species_col]])
                else rep(tools::file_path_sans_ext(basename(f)), n),
      longitude = num(s$lon_col),
      latitude = num(s$lat_col),
      year = num(s$year_col),
      status = if (s$status_col %in% names(d)) tolower(trimws(d[[s$status_col]])) else rep("", n),
      uncertainty_m = num(s$uncertainty_col),
      source_file = rep(basename(f), n),
      source_row = seq_len(n) + 1L,          # row number as seen in a spreadsheet
      stringsAsFactors = FALSE
    )
  })
  do.call(rbind, frames)
}

# Adds 'reason': "" for records kept, otherwise the first problem found
screen_records <- function(df, s) {
  reason <- rep("", nrow(df))
  flag <- function(mask, text) {
    mask[is.na(mask)] <- FALSE
    reason[mask & reason == ""] <<- text
  }
  lon <- df$longitude; lat <- df$latitude
  flag(is.na(lon) | is.na(lat), "missing or non-numeric coordinates")
  flag(abs(lon) > 180 | abs(lat) > 90, "coordinates out of range")
  flag(lon == 0 & lat == 0, "coordinates at (0, 0)")
  flag(is.na(df$species) | df$species %in% c("", "nan", "None"), "no species name")
  flag(df$status %in% tolower(s$exclude_status), "excluded status")
  if (!is.null(s$min_year))
    flag(!is.na(df$year) & df$year < s$min_year, paste("before", s$min_year))
  if (!is.null(s$max_uncertainty_m))
    flag(!is.na(df$uncertainty_m) & df$uncertainty_m > s$max_uncertainty_m,
         paste0("uncertainty over ", formatC(s$max_uncertainty_m, digits = 6, format = "g"), " m"))

  ok <- which(reason == "")
  dup <- duplicated(df[ok, c("species", "longitude", "latitude")])
  reason[ok[dup]] <- "duplicate coordinates"
  df$reason <- reason
  df
}

# ---- Projection --------------------------------------------------------------

centre_of <- function(lon, lat) {
  if (max(lon) - min(lon) > 180) {
    lon0 <- mean(lon %% 360)
    if (lon0 > 180) lon0 <- lon0 - 360
  } else lon0 <- mean(lon)
  c(lon0 = lon0, lat0 = mean(lat))
}

projection_string <- function(lon0, lat0, target_crs = NULL) {
  if (!is.null(target_crs)) {
    if (isTRUE(sf::st_is_longlat(sf::st_crs(target_crs))))
      stop(target_crs, " is geographic (degrees). Use an equal-area CRS in metres.")
    return(target_crs)
  }
  sprintf("+proj=laea +lat_0=%.6f +lon_0=%.6f +datum=WGS84 +units=m +no_defs", lat0, lon0)
}

project_fwd <- function(lon, lat, crs) sf::sf_project(LONLAT, crs, cbind(lon, lat), warn = FALSE)
project_inv <- function(xy, crs) sf::sf_project(crs, LONLAT, xy, warn = FALSE)

# ---- Core: AOO, EOO, thresholds ---------------------------------------------

occupied_cells <- function(xy, cell, x0 = 0, y0 = 0) {
  idx <- cbind(floor((xy[, 1] - x0) / cell), floor((xy[, 2] - y0) / cell))
  idx <- unique(idx)
  idx[order(idx[, 1], idx[, 2]), , drop = FALSE]     # same order as numpy.unique
}

compute_aoo <- function(xy, cell = 2000, shifts = 4L) {
  cell_km2 <- (cell / 1000)^2
  fixed <- occupied_cells(xy, cell)
  best <- list(n = nrow(fixed), x0 = 0, y0 = 0, cells = fixed)
  for (i in seq_len(shifts) - 1L) for (j in seq_len(shifts) - 1L) {
    x0 <- i * cell / shifts; y0 <- j * cell / shifts
    cl <- occupied_cells(xy, cell, x0, y0)
    if (nrow(cl) < best$n) best <- list(n = nrow(cl), x0 = x0, y0 = y0, cells = cl)
  }
  list(cells_fixed = nrow(fixed), cells_min = best$n,
       area_fixed_km2 = nrow(fixed) * cell_km2, area_min_km2 = best$n * cell_km2,
       shift_x_m = best$x0, shift_y_m = best$y0, cell_index = best$cells, cell_size_m = cell)
}

polygon_area <- function(p) {
  x <- p[, 1]; y <- p[, 2]
  abs(sum(x * c(y[-1], y[1]) - c(x[-1], x[1]) * y)) / 2
}

compute_eoo <- function(xy, aoo_km2) {
  pts <- unique(xy)
  hull_xy <- NULL; area <- 0
  if (nrow(pts) >= 3) {
    hp <- pts[grDevices::chull(pts), , drop = FALSE]
    a <- if (nrow(hp) >= 3) polygon_area(hp) else 0
    if (a > 0) { area <- a / 1e6; hull_xy <- hp }
  }
  list(hull_km2 = area, eoo_km2 = max(area, aoo_km2), set_to_aoo = area < aoo_km2, hull_xy = hull_xy)
}

b_category <- function(value_km2, limits) {
  for (cat in names(limits)) if (value_km2 < limits[[cat]]) return(cat)
  NOT_THREATENED
}

cell_polygons <- function(aoo) {
  s <- aoo$cell_size_m
  lapply(seq_len(nrow(aoo$cell_index)), function(k) {
    x <- aoo$shift_x_m + aoo$cell_index[k, 1] * s
    y <- aoo$shift_y_m + aoo$cell_index[k, 2] * s
    rbind(c(x, y), c(x + s, y), c(x + s, y + s), c(x, y + s), c(x, y))
  })
}

# ---- Outputs -----------------------------------------------------------------

safe_name <- function(name) {
  x <- gsub("^_+|_+$", "", gsub("[^A-Za-z0-9]+", "_", name))
  if (nzchar(x)) x else "species"
}

write_spatial_files <- function(out, stem, name, xy, aoo, eoo, crs) {
  pts <- sf::st_sfc(lapply(seq_len(nrow(xy)), function(k) sf::st_point(xy[k, ])), crs = crs)
  cells <- sf::st_sfc(lapply(cell_polygons(aoo), function(r) sf::st_polygon(list(r))), crs = crs)
  layers <- list(
    sf::st_sf(layer = "point", species = name, cell_id = NA_integer_, eoo_km2 = NA_real_, geometry = pts),
    sf::st_sf(layer = "aoo_cell", species = NA_character_, cell_id = seq_along(cells),
              eoo_km2 = NA_real_, geometry = cells)
  )
  gpkg <- file.path(out, "spatial", paste0(stem, ".gpkg"))
  if (file.exists(gpkg)) file.remove(gpkg)
  sf::st_write(sf::st_sf(species = rep(name, length(pts)), geometry = pts), gpkg, layer = "points", quiet = TRUE)
  sf::st_write(sf::st_sf(cell_id = seq_along(cells), geometry = cells), gpkg, layer = "aoo_cells", quiet = TRUE)

  if (!is.null(eoo$hull_xy)) {
    ring <- rbind(eoo$hull_xy, eoo$hull_xy[1, ])
    hull <- sf::st_sfc(sf::st_polygon(list(ring)), crs = crs)
    sf::st_write(sf::st_sf(eoo_km2 = eoo$hull_km2, geometry = hull), gpkg, layer = "eoo_hull", quiet = TRUE)
    max_edge <- max(sqrt(rowSums(diff(ring)^2)))
    hull_dense <- sf::st_segmentize(hull, dfMaxLength = max_edge / 20)   # keeps shape in lon/lat
    layers[[3]] <- sf::st_sf(layer = "eoo_hull", species = NA_character_, cell_id = NA_integer_,
                             eoo_km2 = round(eoo$hull_km2, 3), geometry = hull_dense)
  }
  gj <- file.path(out, "spatial", paste0(stem, ".geojson"))
  if (file.exists(gj)) file.remove(gj)
  sf::st_write(sf::st_transform(do.call(rbind, layers), 4326), gj, driver = "GeoJSON", quiet = TRUE)
  c(geojson = basename(gj), gpkg = basename(gpkg))
}

densify_ring <- function(r, n) {
  pts <- lapply(seq_len(nrow(r) - 1), function(k)
    t(vapply(seq(0, 1 - 1 / n, length.out = n), function(t) r[k, ] + (r[k + 1, ] - r[k, ]) * t, numeric(2))))
  rbind(do.call(rbind, pts), r[nrow(r), ])
}

# Returns NULL, or a message if the basemap could not be added (the map is still saved)
write_map <- function(path, name, xy, aoo, eoo, crs = NULL, basemap = "none", zoom = NULL, cache_dir = NULL) {
  cells <- cell_polygons(aoo)
  title <- sprintf("%s\nEOO %s km\u00b2  |  AOO %s km\u00b2 (%d cells)", name,
                   format(round(eoo$eoo_km2), big.mark = ","),
                   format(round(aoo$area_min_km2), big.mark = ","), aoo$cells_min)
  hull_col <- grDevices::adjustcolor("#9FE1CB", 0.5)
  grDevices::png(path, width = 7, height = 7, units = "in", res = 180)
  on.exit(grDevices::dev.off())
  msg <- NULL

  if (basemap == "none" || is.null(crs)) {
    all_xy <- rbind(xy, do.call(rbind, cells)) / 1000
    graphics::par(mar = c(4.5, 4.5, 4, 1))
    graphics::plot(NA, xlim = range(all_xy[, 1]), ylim = range(all_xy[, 2]), asp = 1,
                   xlab = "km (equal-area projection)", ylab = "km", main = title,
                   cex.main = 0.95, font.main = 1)
    if (!is.null(eoo$hull_xy)) graphics::polygon(eoo$hull_xy / 1000, col = hull_col, border = "#0F6E56")
    for (r in cells) graphics::polygon(r / 1000, col = "#AFA9EC", border = "#534AB7", lwd = 0.6)
    graphics::points(xy / 1000, pch = 19, cex = 0.5, col = "#993C1D")
    legend_bg <- NA
  } else {
    # With a basemap everything is drawn in Web Mercator (EPSG:3857), the projection of the tiles.
    # Areas are still measured in the equal-area projection; this only changes the picture.
    to_m <- function(m) sf::sf_project(crs, "EPSG:3857", m, warn = FALSE)
    pts_m <- to_m(xy)
    span <- max(diff(range(pts_m[, 1])), diff(range(pts_m[, 2])), 1)
    pad <- max(0.15 * span, 3000)
    half <- span / 2 + pad
    cx <- mean(pts_m[, 1]); cy <- mean(pts_m[, 2])
    xlim <- c(min(min(pts_m[, 1]) - pad, cx - half), max(max(pts_m[, 1]) + pad, cx + half))
    ylim <- c(min(min(pts_m[, 2]) - pad, cy - half), max(max(pts_m[, 2]) + pad, cy + half))

    tiles <- tryCatch({
      # .eoo_state$get_tiles lets the tests replace the download; normally it is maptiles::get_tiles
      fetch <- .eoo_state$get_tiles
      if (!is.function(fetch)) {
        if (!requireNamespace("maptiles", quietly = TRUE) || !requireNamespace("terra", quietly = TRUE))
          stop("packages 'maptiles' and 'terra' are not installed")
        fetch <- maptiles::get_tiles
      }
      bb <- sf::st_bbox(c(xmin = xlim[1], ymin = ylim[1], xmax = xlim[2], ymax = ylim[2]), crs = sf::st_crs(3857))
      args <- list(x = bb, provider = BASEMAPS[[basemap]], crop = TRUE, cachedir = cache_dir)
      if (!is.null(zoom)) args$zoom <- as.integer(zoom)
      do.call(fetch, args)
    }, error = function(e) {
      msg <<- sprintf("basemap '%s' not added (%s)", basemap, conditionMessage(e))
      NULL
    })

    if (!is.null(tiles)) {
      terra::plotRGB(tiles, axes = FALSE, mar = c(1, 1, 4, 1))
    } else {
      graphics::par(mar = c(1, 1, 4, 1))
      graphics::plot(NA, xlim = xlim, ylim = ylim, asp = 1, axes = FALSE, xlab = "", ylab = "")
      graphics::rect(xlim[1], ylim[1], xlim[2], ylim[2], col = "#F1EFE8", border = NA)
      graphics::box()
    }
    graphics::title(main = title, cex.main = 0.95, font.main = 1)
    if (!is.null(eoo$hull_xy))
      graphics::polygon(to_m(densify_ring(rbind(eoo$hull_xy, eoo$hull_xy[1, ]), 20)),
                        col = hull_col, border = "#0F6E56")
    for (r in cells)
      graphics::polygon(to_m(r), col = grDevices::adjustcolor("#AFA9EC", 0.85), border = "#534AB7", lwd = 0.6)
    graphics::points(pts_m, pch = 21, cex = 0.6, bg = "#993C1D", col = "white", lwd = 0.4)
    if (!is.null(tiles))   # the credit the provider requires, e.g. (C) OpenStreetMap contributors
      graphics::mtext(maptiles::get_credit(BASEMAPS[[basemap]]), side = 1, line = 0, adj = 1, cex = 0.55)
    legend_bg <- grDevices::adjustcolor("white", 0.85)
  }

  graphics::legend("bottomleft", cex = 0.75, bty = if (is.na(legend_bg)) "n" else "o", bg = legend_bg,
                   legend = c("EOO hull", "AOO cells", "Records"),
                   fill = c(hull_col, "#AFA9EC", NA), border = c("#0F6E56", "#534AB7", NA),
                   pch = c(NA, NA, 19), col = c(NA, NA, "#993C1D"))
  invisible(msg)
}

# ---- One species ---------------------------------------------------------------

assess_species <- function(name, recs, s, out) {
  ctr <- centre_of(recs$longitude, recs$latitude)
  crs <- projection_string(ctr[["lon0"]], ctr[["lat0"]], s$target_crs)
  xy <- project_fwd(recs$longitude, recs$latitude, crs)

  aoo <- compute_aoo(xy, s$cell_size_m, as.integer(s$grid_shifts))
  eoo <- compute_eoo(xy, aoo$area_min_km2)

  notes <- character(0)
  if (nrow(recs) < 3) notes <- c(notes, "fewer than 3 records: no hull, EOO set to AOO")
  else if (is.null(eoo$hull_xy)) notes <- c(notes, "records lie on one line: no hull, EOO set to AOO")
  else if (eoo$set_to_aoo) notes <- c(notes, "hull smaller than AOO: EOO set to AOO")
  if (diff(range(recs$longitude)) > 180)
    notes <- c(notes, "range crosses the 180\u00b0 meridian (handled by centring the projection)")
  b2_fixed <- b_category(aoo$area_fixed_km2, B2_LIMITS)
  b2_min <- b_category(aoo$area_min_km2, B2_LIMITS)
  if (b2_fixed != b2_min)
    notes <- c(notes, sprintf("B2 category depends on grid position (%s unshifted vs %s minimum)", b2_fixed, b2_min))

  stem <- safe_name(name)
  if (isTRUE(s$write_spatial)) write_spatial_files(out, stem, name, xy, aoo, eoo, crs)
  if (isTRUE(s$write_maps)) {
    msg <- write_map(file.path(out, "maps", paste0(stem, ".png")), name, xy, aoo, eoo, crs,
                     s$basemap, s$basemap_zoom, s$basemap_cache_dir)
    if (!is.null(msg)) .eoo_state$basemap_failures <- c(.eoo_state$basemap_failures, paste0(name, ": ", msg))
  }

  yr <- recs$year[!is.na(recs$year)]
  data.frame(
    species = name,
    n_records = nrow(recs),
    eoo_hull_km2 = round(eoo$hull_km2, 2),
    eoo_km2 = round(eoo$eoo_km2, 2),
    aoo_cells_unshifted = aoo$cells_fixed,
    aoo_unshifted_km2 = aoo$area_fixed_km2,
    aoo_cells = aoo$cells_min,
    aoo_km2 = aoo$area_min_km2,
    grid_shift_x_m = aoo$shift_x_m,
    grid_shift_y_m = aoo$shift_y_m,
    B1_eoo_category = b_category(eoo$eoo_km2, B1_LIMITS),
    B2_aoo_category = b2_min,
    year_min = if (length(yr)) min(yr) else NA_real_,
    year_max = if (length(yr)) max(yr) else NA_real_,
    projection = crs,
    notes = paste(notes, collapse = "; "),
    stringsAsFactors = FALSE, check.names = FALSE
  )
}

# ---- Whole run -------------------------------------------------------------------

run_eoo_aoo <- function(s) {
  out <- s$output_dir
  for (sub in c("", "spatial", "maps")) dir.create(file.path(out, sub), showWarnings = FALSE, recursive = TRUE)
  log_file <- file.path(out, "run.log")
  cat("", file = log_file)
  logmsg <- function(level, ...) {
    msg <- paste0(...)
    cat(format(Sys.time(), "%Y-%m-%d %H:%M:%S"), level, msg, "\n", file = log_file, append = TRUE)
    message(level, " ", msg)
  }
  started <- format(Sys.time(), "%Y-%m-%dT%H:%M:%S", tz = "UTC")
  proj_version <- unname(sf::sf_extSoftVersion()["PROJ"])
  .eoo_state$basemap_failures <- character(0)
  logmsg("INFO", "eoo_aoo ", EOO_AOO_VERSION, " (R) | PROJ ", proj_version)

  raw <- read_occurrences(s)
  screened <- screen_records(raw, s)
  kept <- screened[screened$reason == "", ]
  logmsg("INFO", nrow(raw), " records read, ", nrow(kept), " kept, ", nrow(raw) - nrow(kept), " removed")

  utils::write.csv(screened[screened$reason != "", ], file.path(out, "records_removed.csv"), row.names = FALSE, na = "")
  utils::write.csv(kept[, setdiff(names(kept), "reason")], file.path(out, "records_used.csv"), row.names = FALSE, na = "")

  rows <- list(); skipped <- list()
  for (name in sort(unique(kept$species), method = "radix")) {
    recs <- kept[kept$species == name, ]
    if (nrow(recs) < s$min_records) {
      skipped[[length(skipped) + 1]] <- data.frame(species = name, n_records = nrow(recs),
                                                   reason = paste0("fewer than min_records (", s$min_records, ")"))
      logmsg("WARNING", name, " skipped: ", nrow(recs), " records")
      next
    }
    r <- tryCatch(assess_species(name, recs, s, out), error = function(e) {
      skipped[[length(skipped) + 1]] <<- data.frame(species = name, n_records = nrow(recs),
                                                    reason = paste("error:", conditionMessage(e)))
      logmsg("ERROR", name, " failed: ", conditionMessage(e))
      NULL
    })
    if (!is.null(r)) {
      rows[[length(rows) + 1]] <- r
      logmsg("INFO", sprintf("%s: EOO %.1f km2, AOO %.0f km2 (%d cells), B1 %s, B2 %s", name, r$eoo_km2,
                             r$aoo_km2, r$aoo_cells, r$B1_eoo_category, r$B2_aoo_category))
    }
  }

  for (f in .eoo_state$basemap_failures) logmsg("WARNING", f, ". Map saved without it.")
  results <- if (length(rows)) do.call(rbind, rows) else data.frame()
  utils::write.csv(results, file.path(out, "eoo_aoo_results.csv"), row.names = FALSE, na = "")
  if (length(skipped))
    utils::write.csv(do.call(rbind, skipped), file.path(out, "species_skipped.csv"), row.names = FALSE)

  res_txt <- ifelse(screened$reason == "", "kept", screened$reason)
  tab <- sort(table(res_txt), decreasing = TRUE)
  utils::write.csv(data.frame(result = names(tab), records = as.integer(tab)),
                   file.path(out, "screening_summary.csv"), row.names = FALSE)

  files <- list_input_files(s$input)
  meta <- list(
    implementation = "R",
    tool_version = EOO_AOO_VERSION,
    proj_version = proj_version,
    started_utc = started,
    finished_utc = format(Sys.time(), "%Y-%m-%dT%H:%M:%S", tz = "UTC"),
    r_version = paste(R.version$major, R.version$minor, sep = "."),
    packages = list(sf = as.character(utils::packageVersion("sf")),
                    RcppTOML = as.character(utils::packageVersion("RcppTOML"))),
    settings = s,
    inputs = lapply(files, function(f) list(file = f, sha256 = digest::digest(file = f, algo = "sha256"))),
    n_species_assessed = length(rows),
    n_species_skipped = length(skipped),
    thresholds = list(B1_eoo_km2 = as.list(B1_LIMITS), B2_aoo_km2 = as.list(B2_LIMITS)),
    basemap = if (s$basemap == "none" || !isTRUE(s$write_maps)) NULL else list(
      name = s$basemap,
      attribution = if (requireNamespace("maptiles", quietly = TRUE))
        tryCatch(maptiles::get_credit(BASEMAPS[[s$basemap]]), error = function(e) NULL) else NULL,
      zoom = if (is.null(s$basemap_zoom)) "auto" else s$basemap_zoom,
      tiles_retrieved_utc = started,
      species_without_basemap = I(sub(":.*$", "", .eoo_state$basemap_failures)),
      note = "Tiles change over time; the basemap is for display only and does not affect EOO or AOO."
    )
  )
  jsonlite::write_json(meta, file.path(out, "run_metadata.json"), auto_unbox = TRUE, pretty = TRUE, null = "null")
  logmsg("INFO", "Done: ", length(rows), " species assessed, ", length(skipped), " skipped. Outputs in ", out)
  invisible(results)
}
