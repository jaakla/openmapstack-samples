#!/usr/bin/env Rscript
# Headless rayshader 1.0 renderer. No generated or extruded building geometry.
options(rgl.useNULL = TRUE, cores = 6)
Sys.setenv(RGL_USE_NULL = 'TRUE')
suppressPackageStartupMessages({library(rayshader); library(terra); library(sf); library(jsonlite)})
stopifnot(as.character(packageVersion('rayshader')) == '1.0.0')
script_arg = grep('^--file=', commandArgs(), value = TRUE)
script_dir = dirname(normalizePath(sub('^--file=', '', script_arg)))
runtime_lock = fromJSON(file.path(script_dir, 'renderer-packages.lock.json'))
stopifnot(as.character(getRversion()) == runtime_lock$r)
for (i in seq_len(nrow(runtime_lock$packages))) {
  stopifnot(packageDescription(runtime_lock$packages$package[i])$Version == runtime_lock$packages$version[i])
}
args = commandArgs(trailingOnly = TRUE)
if (length(args) != 2) stop('Usage: Rscript render.R canonical-directory render-settings.json')
canonical = normalizePath(args[1])
config = fromJSON(args[2])
dir.create(config$output_dir, recursive = TRUE, showWarnings = FALSE)
started = Sys.time()
set.seed(config$seed)
dem = rast(file.path(canonical, 'terrain.tif'))
stopifnot(nrow(dem) == 601, ncol(dem) == 601, all(res(dem) == 2))
heightmap = raster_to_matrix(dem, verbose = FALSE)
stopifnot(all(is.finite(heightmap)))
# The original compiler stores grid nodes at raster cell centres. Explicit centre
# extent avoids treating the GeoTIFF's extra 1 m border as mesh-node positions.
centres = c(xmin = xmin(dem) + res(dem)[1]/2, xmax = xmax(dem) - res(dem)[1]/2,
            ymin = ymin(dem) + res(dem)[2]/2, ymax = ymax(dem) - res(dem)[2]/2)
stopifnot(all(centres == c(541450, 542650, 6588400, 6589600)))
texture = constant_shade(heightmap, color = '#a4ae91')
if (config$terrain == 'orthophoto') {
  photo = resample(rast(file.path(canonical, 'orthophoto.tif')), dem, method = 'bilinear')
  rgb = array(1, dim = c(nrow(dem), ncol(dem), 4))
  for (band in 1:3) rgb[,,band] = as.matrix(photo[[band]], wide = TRUE) / 255
  rgb[,,4] = apply(is.finite(rgb[,,1:3]), c(1,2), all)
  rgb[!is.finite(rgb)] = 0
  texture = add_overlay(texture, rgb, alpha_layer = 1)
}
plot_3d(texture, heightmap = heightmap, extent = centres, crs = 'EPSG:3301',
        zscale = 2, vertical_exaggeration = 1, geographic_aspect = FALSE,
        solid = TRUE, solid_depth = -8, solid_color = '#b4ac9d',
        shadow = FALSE, background = '#f3f0e9', window_size = c(config$width, config$height))
scene_ids = rgl::ids3d(tags = TRUE)
surface_id = scene_ids$id[grepl('^surface', scene_ids$tag)][1]
surface_vertices = rgl::rgl.attrib(surface_id, 'vertices')
stopifnot(max(abs(apply(surface_vertices, 2, range) -
                   cbind(c(-300, 300), range(heightmap)/2, c(-300, 300)))) < 1e-4)
rm(surface_vertices)
buildings = st_read(file.path(canonical, 'buildings.gpkg'), quiet = TRUE)
stopifnot(st_crs(buildings)$epsg == 3301, sum(buildings$triangles) == 1506527)
uploaded_triangles = 0
for (i in seq_len(nrow(buildings))) {
  render_multipolygonz(buildings[i, ], color = '#d8c7ad',
                      filter_to_extent = FALSE, rgl_tag = paste0('_survey_', buildings$node_id[i]))
  # Independent metric alignment check against the canonical GeoPackage bounds.
  source_xyz = st_coordinates(buildings[i, ])[, 1:3, drop = FALSE]
  expected_bounds = cbind((range(source_xyz[,1]) - mean(centres[1:2])) / 2,
                         range(source_xyz[,3]) / 2,
                         (mean(centres[3:4]) - rev(range(source_xyz[,2]))) / 2)
  ids = rgl::ids3d(tags = TRUE)
  id = ids$id[ids$tag == paste0('obj_survey_', buildings$node_id[i])]
  stopifnot(length(id) == 1)
  indices = rgl::rgl.attrib(id, 'indices')
  triangle_count = length(indices) / 3
  stopifnot(triangle_count == buildings$triangles[i])
  uploaded_triangles = uploaded_triangles + triangle_count
  rendered_bounds = apply(rgl::rgl.attrib(id, 'vertices'), 2, range)
  stopifnot(max(abs(rendered_bounds - expected_bounds)) < 1e-3)
  if (i %% 25 == 0) message('Uploaded ', i, '/', nrow(buildings), ' survey nodes')
}
rm(buildings); gc()
message('Path tracing ', config$width, ' x ', config$height, ', ', config$samples, ' samples')
render_highquality(filename = file.path(config$output_dir, 'toompea.png'),
  width = config$width, height = config$height, samples = config$samples,
  sample_method = 'sobol_blue', min_variance = 0,
  # render_highquality rotates the rgl scene 180 degrees around Y. These camera
  # coordinates reproduce the original sample's southwest view after that rotation.
  camera_location = c(385, 380, -460), camera_lookat = c(52.5, 15, -22.5),
  fov = 0, ortho_dimensions = c(500, 375),
  # The default disk-light path clips radiance in the tested Linux ARM runtime.
  # An explicit finite studio light and the CPU RTIOW integrator were inspected.
  light = FALSE,
  scene_elements = rayrender::sphere(x = -600, y = 900, z = 300, radius = 140,
                         material = rayrender::light(color = '#fff3dc', intensity = 80)),
  ground_material = rayrender::diffuse(color = '#f3f0e9'),
  backgroundhigh = '#ffffff', backgroundlow = '#ededed',
  ambient_light = TRUE, iso = 100, tonemap = 'reinhard', bloom = FALSE,
  integrator_type = 'rtiow', max_depth = 12, roulette_active_depth = 5, denoise = FALSE,
  parallel = TRUE, interactive = FALSE, preview = FALSE, progress = TRUE)
capture.output(sessionInfo(), file = file.path(config$output_dir, 'sessionInfo.txt'))
write_json(list(settings = config, elapsed_seconds = as.numeric(difftime(Sys.time(), started, units = 'secs')),
                renderer = as.character(packageVersion('rayshader')), crs = 'EPSG:3301',
                extent_cell_centres = centres, zscale = 2, vertical_exaggeration = 1,
                source_triangles = 1506527, uploaded_triangles = uploaded_triangles, source_nodes = 195,
                lighting = list(type = 'finite spherical studio light', position_scene = c(-600,900,300), radius_scene = 140, intensity = 80),
                integrator = 'rtiow', max_depth = 12, tonemap = 'reinhard',
                camera_location = c(385,380,-460), camera_lookat = c(52.5,15,-22.5), ortho_dimensions = c(500,375),
                metric_alignment_checks = 'Terrain and all 195 building-node XYZ bounds passed (scene tolerance 0.001 = 2 mm). This checks coordinate conversion, not survey accuracy.',
                note = 'Illustrative lighting and neutral materials; uncorrected EGM96/EH2000 source datums.'),
           file.path(config$output_dir, 'render-report.json'), pretty = TRUE, auto_unbox = TRUE)
rgl::close3d()
