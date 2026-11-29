# CTRON Mozaik converter

A local Python 3 converter for Mozaik product libraries. It reads the original product files, produces a product-by-product compatibility report, and packages selected editable cabinet drafts for Cabinitron. No network or Mozaik installation is required to run the converter.

Targets the [CTRON v1.0.0 specification](https://github.com/from-trees/ctron-parametric-object/tree/6b28f97b6202028a5ff94deca2b2c13e0f5f1065). Propose changes to the exchange contract upstream first.

## Review and import

1. Run `python3 mozaik.py review "Library.zip" --output review.json`. A library folder or individual .moz file also works. Supplying the full library allows the converter to find its parameters and companion model paths.
2. Inspect each product's diagnostics, source part schedule, material overrides, hardware, formulas and machining records. The report contains shop-specific information and can be kept local. An eligible product has a candidate definition and selection ID. Use the reviewId from the top of the report in the next step.
3. Run `python3 mozaik.py pack "Library.zip" --review-id REVIEW_ID --select PRODUCT_ID --output drafts.cabinitron.zip`. Repeat --select for additional products. A change to the reviewed source records or stock settings requires another review. Up to 100 drafts fit in a package.
4. In the destination business cabinet catalog, open **Native library packages**, select the business library and open the package. Inspect the entry descriptions before importing the drafts. Verify the saved cabinet, resize it and compare the native parts, hardware, machining and pricing with the source before publishing or fabricating.

For explicit blanks, supply `--stock thicknesses.json` to both commands. This is a JSON object mapping a source role to **destination stock thickness in inches**, for example `{"UEnd":0.75,"Bottom":0.75,"UBack":0.25,"AdjustableShelf":0.75,"Door":0.75}`. Use your stock measurements. The example is not a recommended substitution for material in a source cabinet.

## Supported behavior

| Source | Result |
| --- | --- |
| Product Properties XML headers 2/9 and 2/11 | Read name, source ID and library, dimension limits, stretch flags, and envelope. Convert millimetres to inches. |
| Recognized v5 parameter tables | Resolve library parameters relative to each product, then apply its product overrides. Retain source formulas in the review. A valid middle reveal supplies the draft reveal; differing edge reveals require review. |
| Rectangular, stretchable cabinets | Translate the FrontFace row links, opening assignments and relative A/C spans into ordered horizontal and vertical native divisions. Door pairs stay together; drawers and unfaced spans retain their own openings. Appliance supports, clearances, front gaps and locked source resize behavior require review. Ambiguous assignments, nonrectangular and model-driven products are excluded. |
| Recognized stock roles at verified orientations | Translate measured positions and blank dimensions for supported doors, sides, backs, bottoms and adjustable shelves. Respect mapped thickness. Preserve identifiable hinge hand. Omitted specialty rails are identified individually. Where a supported explicit assembly cannot be built, offer an opening-layout draft with the limitation recorded. |
| Hardware, materials and joints | Inventory source selections, drawer systems and fastener quantities. Unmatched source hardware remains unresolved. The destination selects the actual hardware, material stock and rates. |
| Drills, line boring, toolpaths and shapes | Record operation attributes and child records in their source frame for comparison. No source toolpath is issued to a machine. Folded blanks, unsupported poses, source profiles and manufacturing-specific operations require shop review. |
| Provenance | Record source identifier, source path and library, product digest, parameter-file digest, and the review identity. Native entries carry the product digest and link to the review digest in their description. |

The adapter classifies features as **exact**, **approximate**, **unsupported** or **unresolved**. A package represents a reviewed design draft. Source prices are excluded; Cabinitron computes costs and manufacturing outputs from the destination's native construction and purchasing systems.

## Verification

Run `python3 -m unittest discover -s test`. The checked-in .moz is a small authored test fixture. The two real cabinet libraries used for private verification are available from the publisher. [Cadmate fingerpull cabinets](https://cadmate.helpjuice.com/en_AU/products-cabinets/fingerpull-cabinets-with-ends-to-the-floor) · [Cadmate Miter Fold library](https://cadmate.helpjuice.com/en_AU/products-cabinets/miter-fold-library-instructions) · [Peppermodern appliance library](https://peppermodern.com/resources)

## Export an L-shaped cabinet bottom

The review lists a supported bottom under its own `sourceParts` entry as `bottomProfile`. Its six points, blank dimensions and placement come from the bottom panel in millimetres. This works independently of whole-cabinet eligibility. The original point attributes, banding flags and resize equations are retained in the review.

For a horizontal, single sheet bottom, export a CTRON v1 fabricated component at the reviewed size. Use the same source and stock map as the review, the product ID, and the zero-based index of the bottom in its part schedule.

```sh
python3 mozaik.py bottom Library.zip --stock thicknesses.json \
  --review-id REVIEW_ID --select PRODUCT_ID --part-index 11 \
  --material "Birch plywood" --grain length --corner radius --output bottom.json
```

Supply the actual sheet material, grain direction and Bottom thickness in inches. For a type-1 inside point, confirm the treatment and dimension against a drawing or Mozaik first. Choose `radius` for a tangent quarter-circle or `bevel` for an equal-setback diagonal. Omit the option for a sharp point. The exported inch mesh carries the source placement and a local closed surface. Radial facets deviate from the arc by at most 0.05 mm. This is a shaped blank at one size. Edge banding, installation, toolpaths and resizing require separate review. Additional part machining, curved outer edges and unsupported poses block component export.

## Import a whole two-face corner cabinet

Run `review` and `pack` with the same `--stock` map and `--cabinet-corner radius` or `--cabinet-corner bevel`. Check the marked inside corner against a shop drawing. Supply measured thicknesses for each wood role present, including nailers and fingerpull rails. Select the product IDs from the review and open the resulting ZIP in Cabinitron's cabinet catalog.

The fitted-stock reader preserves individual ends, backs, rails, shaped bottoms and shelves, and the separate closed door leaves on each face. Resize width or depth to change the corresponding face span. Paired fronts share its change; stock gauges, fixed returns and the toe clearance stay fixed. The shelf follows the cabinet height. A Gola L channel carries its purchased installation envelope. Verify the supplier section, hinge motion and machining before fabrication.

Whole-corner packages require a reader supporting the [fitted-stock proposal](https://github.com/from-trees/ctron-parametric-object/tree/5ae20b35a022846383c889154a42d4f76b32142a/proposals/fitted-stock). The original v1 adapter remains available for rectangular layouts and standalone bottom export.
