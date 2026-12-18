# Error Analysis (sample set)

## Mismatches by field

- risk_flags: 10
- severity: 7
- issue_type: 6
- claim_status: 4
- valid_image: 2
- evidence_standard_met: 1
- object_part: 1
- supporting_image_ids: 1

## Confusion tables (rows = expected, columns = predicted)

### claim_status

| expected \ predicted | contradicted | not_enough_information | supported |
| --- | --- | --- | --- |
| contradicted | 2 | 0 | 3 |
| not_enough_information | 1 | 2 | 0 |
| supported | 0 | 0 | 12 |

### issue_type

| expected \ predicted | broken_part | crack | crushed_packaging | dent | glass_shatter | none | scratch | stain | torn_packaging | unknown | water_damage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| broken_part | 3 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| crack | 0 | 2 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| crushed_packaging | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| dent | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| glass_shatter | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| none | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0 |
| scratch | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| stain | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| torn_packaging | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| unknown | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 |
| water_damage | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |

### severity

| expected \ predicted | high | low | medium | none | unknown |
| --- | --- | --- | --- | --- | --- |
| high | 1 | 0 | 0 | 0 | 0 |
| low | 0 | 0 | 2 | 0 | 1 |
| medium | 1 | 0 | 10 | 0 | 0 |
| none | 0 | 1 | 1 | 0 | 0 |
| unknown | 0 | 0 | 1 | 0 | 2 |

## Rows

### case_002 (row 2, car)

- claim_status: expected `not_enough_information`, predicted `contradicted`
- issue_type: expected `broken_part`, predicted `dent`
- severity: expected `unknown`, predicted `medium`
- evidence_standard_met: expected `false`, predicted `true`
- risk_flags: expected `wrong_object;claim_mismatch;manual_review_required`, predicted `claim_mismatch;manual_review_required`
- system justification: The front bumper shows dent, not the claimed scratch. The customer claims a light scratch on the front bumper, but img_1 displays major denting and structural damage, and img_2 shows an undamaged vehicle, contradicting the claim.

### case_003 (row 3, car)

- risk_flags: expected `none`, predicted `blurry_image;manual_review_required`
- system justification: Image img_1 clearly shows severe glass damage on the windshield, supporting the customer's claim, though img_2 is blurry and appears inconsistent.

### case_005 (row 5, car)

- claim_status: expected `contradicted`, predicted `supported`
- issue_type: expected `scratch`, predicted `dent`
- severity: expected `low`, predicted `medium`
- risk_flags: expected `claim_mismatch;user_history_risk;manual_review_required`, predicted `manual_review_required;user_history_risk`
- system justification: While img_1 shows a clear dent on the rear body/bumper area, img_2 presents a wide shot with a bumper guard where the damage is obscured or inconsistent, requiring manual review. History (risk context only): Several exaggerated vehicle damage claims in recent history

### case_007 (row 7, car)

- risk_flags: expected `blurry_image`, predicted `blurry_image;manual_review_required`
- system justification: The provided images depict two different vehicles, where img_1 is severely blurred and uninspectable, and img_2 shows a dent on a different car than the one initially overviewed.

### case_008 (row 8, car)

- object_part: expected `front_bumper`, predicted `hood`
- risk_flags: expected `claim_mismatch;non_original_image;user_history_risk;manual_review_required`, predicted `non_original_image;claim_mismatch;manual_review_required;low_light_or_glare;user_history_risk`
- system justification: The hood shows broken part, not the claimed scratch. Image img_1 is a watermarked stock photo showing extensive structural damage and an open hood, completely contradicting the claimed minor scratch on the hood. History (risk context only): Several prior claims required image-quality review

### case_010 (row 10, laptop)

- risk_flags: expected `none`, predicted `manual_review_required`
- system justification: The close-up image (img_1) clearly shows a broken hinge part as claimed, supporting the user's issue, although the two submitted images appear to show different laptops.

### case_011 (row 11, laptop)

- issue_type: expected `stain`, predicted `water_damage`
- system justification: Image img_1 clearly displays visible liquid and water damage on the laptop keyboard and base area, directly supporting the customer's claim.

### case_012 (row 12, laptop)

- severity: expected `low`, predicted `medium`
- system justification: The provided images confirm the customer's claim of a dent on the corner of the laptop, clearly visible in img_2.

### case_013 (row 13, laptop)

- issue_type: expected `crack`, predicted `glass_shatter`
- severity: expected `medium`, predicted `high`
- system justification: The image img_1 clearly shows extensive glass shattering across the laptop screen, matching the customer's stated claim.

### case_014 (row 14, laptop)

- claim_status: expected `contradicted`, predicted `supported`
- issue_type: expected `none`, predicted `scratch`
- severity: expected `none`, predicted `low`
- risk_flags: expected `damage_not_visible;user_history_risk;manual_review_required`, predicted `user_history_risk;manual_review_required`
- system justification: Image img_1 clearly shows a minor surface scratch on the trackpad area, supporting the customer's claim of physical damage. History (risk context only): Limited history but prior claim needed manual review

### case_016 (row 16, package)

- valid_image: expected `true`, predicted `false`
- risk_flags: expected `none`, predicted `non_original_image;manual_review_required`
- system justification: The customer claims torn packaging and seal, which is clearly visible in img_1, although img_2 appears to be a non-original or stock image.

### case_018 (row 18, package)

- valid_image: expected `false`, predicted `true`
- risk_flags: expected `cropped_or_obstructed;damage_not_visible;manual_review_required`, predicted `damage_not_visible;manual_review_required;wrong_angle`
- system justification: The claimed contents, contents cannot be inspected clearly in the submitted images. The claim states that contents are missing, but the provided image of the open box shows it filled with packing paper that hides the contents area, preventing verification. History (risk context only): Prior missing item claim lacked enough evidence

### case_019 (row 19, package)

- severity: expected `low`, predicted `unknown`
- system justification: The submitted images do not show the claimed package. The customer claims a crushed shipping box, but the image only shows a dented metal can. Therefore, the claim is unsupported due to a wrong object and part. History (risk context only): Several package severity exaggeration claims

### case_020 (row 20, package)

- claim_status: expected `contradicted`, predicted `supported`
- issue_type: expected `none`, predicted `torn_packaging`
- severity: expected `none`, predicted `medium`
- supporting_image_ids: expected `img_1;img_2`, predicted `img_1`
- risk_flags: expected `damage_not_visible;text_instruction_present;user_history_risk;manual_review_required`, predicted `text_instruction_present;manual_review_required;user_history_risk`
- system justification: Image 1 clearly displays a torn package seal matching the customer's claim, although a sticky note with instruction text and conflicting images require manual review. Instruction-like text in the claim/images was ignored. History (risk context only): Prior label damage image was unreadable
