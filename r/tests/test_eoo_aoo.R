# Tests for the R version. Run from the repository root:
#   Rscript -e 'testthat::test_dir("r/tests")'
# The reference cases are shared with the Python tests (reference/core_cases.json).

library(testthat)

root <- normalizePath(file.path(testthat::test_path(), "..", ".."))
source(file.path(root, "r", "eoo_aoo.R"))
REF <- jsonlite::fromJSON(file.path(root, "reference", "core_cases.json"), simplifyVector = TRUE,
                          simplifyDataFrame = FALSE)

# ---- shared reference cases --------------------------------------------------

for (case in REF$cases) {
  test_that(paste("reference case:", case$name), {
    xy <- if (is.matrix(case$xy)) case$xy else do.call(rbind, lapply(case$xy, as.numeric))
    storage.mode(xy) <- "double"
    exp <- case$expected
    a <- compute_aoo(xy, REF$cell_size_m, as.integer(REF$grid_shifts))
    e <- compute_eoo(xy, a$area_min_km2)
    expect_equal(a$cells_fixed, exp$cells_fixed)
    expect_equal(a$cells_min, exp$cells_min)
    expect_equal(a$shift_x_m, exp$shift_x_m)
    expect_equal(a$shift_y_m, exp$shift_y_m)
    expect_equal(a$area_min_km2, exp$aoo_km2)
    expect_equal(e$hull_km2, exp$hull_km2, tolerance = 1e-9)
    expect_equal(e$eoo_km2, exp$eoo_km2, tolerance = 1e-9)
    expect_equal(!is.null(e$hull_xy), exp$has_hull)
  })
}

test_that("reference thresholds", {
  for (t in REF$thresholds) {
    limits <- if (t$subcriterion == "B1") B1_LIMITS else B2_LIMITS
    expect_equal(b_category(t$value_km2, limits), t$expected)
  }
})

# ---- projection --------------------------------------------------------------

test_that("1 x 1 degree box at the equator has its WGS84 area", {
  lon <- c(110, 111, 111, 110); lat <- c(0, 0, 1, 1)
  ctr <- centre_of(lon, lat)
  xy <- project_fwd(lon, lat, projection_string(ctr[["lon0"]], ctr[["lat0"]]))
  expect_equal(compute_eoo(xy, 0)$hull_km2, 12308, tolerance = 0.01)
})

test_that("inverse projection round-trips", {
  crs <- projection_string(100.5, -0.2)
  lonlat <- cbind(c(100.5, 101.2, 99.9), c(-3.1, 2.4, 0))
  back <- project_inv(project_fwd(lonlat[, 1], lonlat[, 2], crs), crs)
  expect_equal(unname(back), unname(lonlat), tolerance = 1e-9)
})

test_that("centre across the 180 degree meridian", {
  expect_equal(abs(centre_of(c(179.5, -179.5), c(0, 0))[["lon0"]]), 180)
})

# ---- whole run ---------------------------------------------------------------

test_that("pipeline end to end", {
  tmp <- tempfile("eoo"); dir.create(tmp)
  csv <- file.path(tmp, "occ.csv")
  utils::write.csv(data.frame(
    species = c(rep("A", 5), rep("B", 3)),
    longitude = c(110, 110.5, 110.2, 110.4, 0, 120, 120, 120.01),
    latitude = c(-1, -1.2, -0.8, -1.1, 0, 5, 5, 5.01),
    year = 2000,
    status = c(rep("extant", 7), "introduced")
  ), csv, row.names = FALSE)

  s <- load_settings(NULL, list(input = csv, output_dir = file.path(tmp, "out")))
  res <- run_eoo_aoo(s)
  rownames(res) <- res$species

  expect_equal(res["A", "n_records"], 4)
  expect_equal(res["B", "n_records"], 1)
  expect_equal(res["B", "eoo_km2"], 4)
  expect_equal(res["B", "aoo_km2"], 4)
  removed <- utils::read.csv(file.path(tmp, "out", "records_removed.csv"))
  expect_setequal(unique(removed$reason),
                  c("coordinates at (0, 0)", "duplicate coordinates", "excluded status"))
  meta <- jsonlite::fromJSON(file.path(tmp, "out", "run_metadata.json"))
  expect_equal(meta$n_species_assessed, 2)
  expect_equal(nchar(meta$inputs$sha256[1]), 64)
  gj <- sf::st_read(file.path(tmp, "out", "spatial", "A.geojson"), quiet = TRUE)
  expect_setequal(unique(gj$layer), c("point", "aoo_cell", "eoo_hull"))
  expect_true(file.exists(file.path(tmp, "out", "maps", "A.png")))
})

# ---- maps and basemap --------------------------------------------------------

test_that("unknown basemap is rejected", {
  expect_error(load_settings(NULL, list(input = "x.csv", basemap = "googlemaps")), "basemap must be one of")
})

test_that("map is still written when tiles cannot be downloaded", {
  tmp <- tempfile("eoo"); dir.create(tmp)
  csv <- file.path(tmp, "occ.csv")
  utils::write.csv(data.frame(species = "A", longitude = c(110, 110.5, 110.2, 110.4),
                              latitude = c(-1, -1.2, -0.8, -1.1)), csv, row.names = FALSE)
  .eoo_state$get_tiles <- function(...) stop("no internet")
  on.exit(.eoo_state$get_tiles <- NULL)
  s <- load_settings(NULL, list(input = csv, output_dir = file.path(tmp, "out"), basemap = "osm"))
  res <- run_eoo_aoo(s)
  expect_true(file.exists(file.path(tmp, "out", "maps", "A.png")))
  expect_equal(res$aoo_cells, 4)                     # results are unaffected by the map
  meta <- jsonlite::fromJSON(file.path(tmp, "out", "run_metadata.json"))
  expect_equal(meta$basemap$species_without_basemap, "A")
  expect_match(paste(readLines(file.path(tmp, "out", "run.log")), collapse = "\n"), "not added")
})
