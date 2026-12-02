# KnifeField

KnifeField is an offline teaching workbench for quantitative visible-light knife-edge imaging. It measures how a specimen turns light at each native detector pixel, how much direct light remains and whether a separate cutoff exposure agrees with the prediction. All included captures and support masks are software-generated.

## Start

From this directory, run docker compose up -d --build and open http://127.0.0.1:20641. The Compose service uses its own named optical-library volume. Port 8080 is the internal service port. KNIFEFIELD_HOST_PORT changes the published local port and KNIFEFIELD_VOLUME selects a different named volume. For a local Python 3.11 installation, install requirements.lock into an isolated environment, then run start.sh with PORT set to 20641. The stock Dockerfile can install matching wheels without network access when the wheelhouse is supplied. The source ZIP omits the wheelhouse, which is runtime infrastructure.

Click **Load teaching set** for two separately generated captures of the same fictitious cell. Both keep their original 16-bit photo bytes and independently encoded support masks. Run **Two-axis deflection** first. Click a detector pixel to see the native location, current layer result and supporting original codes. Switch to the individual axis layers to see where only one direction remains measurable.

## Review the image set

- **Original & mask** shows raw values, retained coverage and ADC endpoints. The download area includes the untouched capture ZIP, independent PNG source packet and a contact sheet.
- **Dark / empty-cell correction** normalizes measured ADU against the independent covered and empty-cell originals. The reference stability view shows whether repeated original values agree.
- **Known-tilt calibration** fits a global finite-source curve from independently declared angle steps. It reports the center, width and actual frame support. **Known-tilt witness** can withhold a whole reference exposure and evaluate it using the remaining training exposures.
- **One-axis deflection** compares complementary knife-edge measurements and returns signed angular deflection. **Direct transmission** uses the independent no-cutoff frame and reports the closure of the opposed pair separately.
- **Two-axis deflection** gives a signed two-dimensional field from the complementary orthogonal pairs. Vector magnitudes use joint support. Set **Vectors** to show or hide the arrows.
- **Native cross-section** reads the requested original pixel path. **Native station ledger** reads circular apertures on one shared optical support subset.
- **Independent cutoff check** compares predicted and observed raw codes of a separate direction. The legend distinguishes observed-only, prediction-only, compared and missing cells. **Angular acceptance** examines the centerline relative to a chosen receiver axis and records areas of connected regions.
- **Compare a repeat scan** recalibrates each acquisition independently and compares the original-coordinate results where both have support. **Review the original pair** checks the exact image identity and common coverage before interpreting calibrated changes.

Save an analysis, then open it under **Saved analyses**. Saving pins the input packet hashes, settings, support flags and numerical results. **Replay calculation** recomputes the same stored parameters on the original input. The evidence ZIP contains originals, data layers, PNG displays and a measurement CSV. The **Evidence library** verifies the file inventory and recomputes the result before restoring a saved package.

## Native source format

A native ZIP holds manifest.json, frames/<id>.png and masks/<id>.png. For individual files, download a separate PNG source packet and use its setup.json as a template. **Assemble original files** verifies the original 16-bit grayscale PNGs and binary 8-bit grayscale covers, hashes the original bytes and builds the native capture. Pixel position (0,0) names the upper-left center. Positions are column and row. The metric origin is supplied in millimeters. Angle 0° points toward increasing columns, 90° toward increasing rows. A region is left, top, right exclusive and bottom exclusive.

The native model uses a global Gaussian source profile per orthogonal direction, approximate small-angle independent Cartesian widths and one calibrated input grid. Numerical results distinguish dark/open reference gaps, detector limits and the calibrated angular tails. Supported angular sectors describe the centerline. The shipped simulator is intended for single-plane classroom exercises. It does not infer material thickness, absolute 3-D geometry or the full angular distribution.

A capture may have up to 55 exposures, 80,000 pixels per image and sides up to 384 pixels. The capture ZIP limit is 28 MiB and the evidence ZIP limit is 64 MiB. The browser displays a preview. Download the original or lossless numerical ZIP to retain full precision. The local SQLite store holds up to 90 captures and 150 saved analyses subject to its 760 MiB data budget.
