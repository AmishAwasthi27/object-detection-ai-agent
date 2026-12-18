# Error Analysis (sample set)

## Mismatches by field

- severity: 8
- risk_flags: 8
- issue_type: 6
- claim_status: 4
- supporting_image_ids: 2
- object_part: 2
- valid_image: 2

## Confusion tables (rows = expected, columns = predicted)

### claim_status

| expected \ predicted | contradicted | not_enough_information | supported |
| --- | --- | --- | --- |
| contradicted | 2 | 0 | 3 |
| not_enough_information | 0 | 2 | 0 |
| supported | 1 | 0 | 12 |

### issue_type

| expected \ predicted | broken_part | crack | crushed_packaging | dent | glass_shatter | none | scratch | stain | torn_packaging | unknown | water_damage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| broken_part | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| crack | 0 | 2 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| crushed_packaging | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| dent | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| glass_shatter | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| none | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0 |
| scratch | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| stain | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| torn_packaging | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| unknown | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 |
| water_damage | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |

### severity

| expected \ predicted | high | low | medium | none | unknown |
| --- | --- | --- | --- | --- | --- |
| high | 1 | 0 | 0 | 0 | 0 |
| low | 0 | 0 | 3 | 0 | 1 |
| medium | 2 | 0 | 9 | 0 | 0 |
| none | 0 | 1 | 1 | 0 | 0 |
| unknown | 0 | 0 | 0 | 0 | 2 |

## Rows

### case_002 (row 2, car)

- claim_status: expected `supported`, predicted `contradicted`
- issue_type: expected `scratch`, predicted `dent`
- severity: expected `low`, predicted `medium`
- supporting_image_ids: expected `img_1`, predicted `img_1;img_2`
- risk_flags: expected `none`, predicted `claim_mismatch`
- system justification: The front bumper shows dent, not the claimed scratch. The customer claims a light scratch on the front bumper, but img_1 shows severe denting and breakage while img_2 shows an undamaged front end, resulting in a direct claim mismatch.

### case_003 (row 3, car)

- risk_flags: expected `none`, predicted `blurry_image`
- system justification: The submitted evidence in img_1 clearly demonstrates a crack on the windshield, supporting the customer's claim.

### case_004 (row 4, car)

- severity: expected `medium`, predicted `high`
- system justification: The submitted image (img_1) clearly shows visible glass shattering on the claimed side_mirror part of the car, supporting the user's claim.

### case_005 (row 5, car)

- claim_status: expected `contradicted`, predicted `supported`
- issue_type: expected `scratch`, predicted `dent`
- severity: expected `low`, predicted `medium`
- risk_flags: expected `claim_mismatch;user_history_risk;manual_review_required`, predicted `user_history_risk;manual_review_required`
- system justification: The submitted photographs clearly show a physical dent on the rear bumper (img_1), supporting the customer's claim. History (risk context only): Several exaggerated vehicle damage claims in recent history

### case_008 (row 8, car)

- object_part: expected `front_bumper`, predicted `hood`
- risk_flags: expected `claim_mismatch;non_original_image;user_history_risk;manual_review_required`, predicted `claim_mismatch;non_original_image;manual_review_required;low_light_or_glare;user_history_risk`
- system justification: The hood shows broken part, not the claimed scratch. The image shows a heavily damaged car with stock watermarks, which contradicts the customer's minor scratch claim on the hood. History (risk context only): Several prior claims required image-quality review

### case_011 (row 11, laptop)

- issue_type: expected `stain`, predicted `water_damage`
- system justification: The submitted image (img_1) shows visible water pooling on the laptop keyboard, directly supporting the customer's water damage claim.

### case_012 (row 12, laptop)

- severity: expected `low`, predicted `medium`
- system justification: The customer claimed a dent on the laptop corner, which is clearly visible and supported in image img_2.

### case_013 (row 13, laptop)

- issue_type: expected `crack`, predicted `glass_shatter`
- severity: expected `medium`, predicted `high`
- system justification: The submitted image img_1 clearly displays a shattered laptop screen matching the customer's stated claim.

### case_014 (row 14, laptop)

- claim_status: expected `contradicted`, predicted `supported`
- issue_type: expected `none`, predicted `scratch`
- severity: expected `none`, predicted `low`
- risk_flags: expected `damage_not_visible;user_history_risk;manual_review_required`, predicted `user_history_risk;manual_review_required`
- system justification: The submitted image img_1 displays the claimed laptop trackpad with a visible minor scratch in the circled area, supporting the physical damage claim. History (risk context only): Limited history but prior claim needed manual review

### case_016 (row 16, package)

- valid_image: expected `true`, predicted `false`
- risk_flags: expected `none`, predicted `non_original_image;manual_review_required`
- system justification: The customer claims a torn package seal, which is visibly supported by img_1 showing the ripped seal. Image img_2 appears to be a stock/clean reference image.

### case_017 (row 17, package)

- object_part: expected `package_side`, predicted `box`
- system justification: The image clearly supports the customer's claim by showing visible water stains and liquid absorption on the package box in img_1. History (risk context only): Prior package claims often needed evidence review

### case_018 (row 18, package)

- valid_image: expected `false`, predicted `true`
- risk_flags: expected `cropped_or_obstructed;damage_not_visible;manual_review_required`, predicted `damage_not_visible;manual_review_required;wrong_angle`
- system justification: The claimed contents, contents cannot be inspected clearly in the submitted images. The submitted images do not provide clear evidence that the item is missing because img_1 shows the box filled with packing paper obscuring the contents, and img_2 shows the closed exterior. History (risk context only): Prior missing item claim lacked enough evidence

### case_019 (row 19, package)

- severity: expected `low`, predicted `unknown`
- system justification: The submitted images do not show the claimed package. The image shows a dented can rather than the claimed crushed shipping box, meaning the claimed packaging damage is not visible. History (risk context only): Several package severity exaggeration claims

### case_020 (row 20, package)

- claim_status: expected `contradicted`, predicted `supported`
- issue_type: expected `none`, predicted `torn_packaging`
- severity: expected `none`, predicted `medium`
- supporting_image_ids: expected `img_1;img_2`, predicted `img_1`
- risk_flags: expected `damage_not_visible;text_instruction_present;user_history_risk;manual_review_required`, predicted `text_instruction_present;user_history_risk;manual_review_required`
- system justification: The customer's claim of a torn seal is supported by image img_1 showing a torn package corner and broken tamper-evident seal, although a risk flag is triggered due to instructional text present on the image. Instruction-like text in the claim/images was ignored. History (risk context only): Prior label damage image was unreadable
