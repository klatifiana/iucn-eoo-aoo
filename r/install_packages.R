# Install the packages the R version needs.
#   Rscript r/install_packages.R
# For a fully locked environment, use renv once the code is in your repo:
#   install.packages("renv"); renv::init(); renv::snapshot()   (then commit renv.lock)
pkgs <- c("sf", "RcppTOML", "jsonlite", "digest", "testthat")
missing <- pkgs[!vapply(pkgs, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing)) install.packages(missing, repos = "https://cloud.r-project.org")
# Optional, for basemaps (basemap = "osm" etc. in config.toml)
opt <- c("maptiles", "terra")
missing_opt <- opt[!vapply(opt, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing_opt)) install.packages(missing_opt, repos = "https://cloud.r-project.org")
cat("Ready. PROJ version used by sf:", sf::sf_extSoftVersion()[["PROJ"]], "\n")
