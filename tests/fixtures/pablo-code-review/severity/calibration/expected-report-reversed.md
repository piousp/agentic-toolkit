# Severity calibration
- Labeled: 5 of 6 rows (unlabeled: 1)
- Floors: change 0.50, block 0.70

## Agreement by label
| Label | Labeled | Agents agree | Model agrees | Model top agrees | Abstained | Failed |
|---|---|---|---|---|---|---|
| BLOCK | 2 | 1 | 2 | 2 | 0 | 0 |
| HIGH | 0 | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 1 | 1 | 1 | 1 | 1 | 0 |
| LOW | 2 | 1 | 0 | 0 | 0 | 0 |
| NIT | 0 | 0 | 0 | 0 | 0 | 0 |
| All | 5 | 3 | 3 | 3 | 1 | 0 |

## Agents against the labels
| Label \ Agents | BLOCK | HIGH | MEDIUM | LOW | NIT |
|---|---|---|---|---|---|
| BLOCK | 1 | 1 | 0 | 0 | 0 |
| HIGH | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 0 | 0 | 1 | 0 | 0 |
| LOW | 0 | 0 | 1 | 1 | 0 |
| NIT | 0 | 0 | 0 | 0 | 0 |

## Model against the labels
| Label \ Model | BLOCK | HIGH | MEDIUM | LOW | NIT |
|---|---|---|---|---|---|
| BLOCK | 2 | 0 | 0 | 0 | 0 |
| HIGH | 0 | 0 | 0 | 0 | 0 |
| MEDIUM | 0 | 0 | 1 | 0 | 0 |
| LOW | 1 | 0 | 0 | 0 | 1 |
| NIT | 0 | 0 | 0 | 0 | 0 |

## Change floor sweep (block floor 0.70, or the change floor when higher)
| Floor | Model agrees | Changes | Fixed | Broke | Net |
|---|---|---|---|---|---|
| 0.40 | 3 | 3 | 1 | 1 | 0 |
| 0.45 | 3 | 3 | 1 | 1 | 0 |
| 0.50 | 3 | 3 | 1 | 1 | 0 |
| 0.55 | 4 | 2 | 1 | 0 | 1 |
| 0.60 | 4 | 2 | 1 | 0 | 1 |
| 0.65 | 4 | 2 | 1 | 0 | 1 |
| 0.70 | 4 | 2 | 1 | 0 | 1 |
| 0.75 | 4 | 1 | 1 | 0 | 1 |
| 0.80 | 3 | 0 | 0 | 0 | 0 |
| 0.85 | 3 | 0 | 0 | 0 | 0 |
| 0.90 | 3 | 0 | 0 | 0 | 0 |
| 0.95 | 3 | 0 | 0 | 0 | 0 |

## Block floor sweep (change floor 0.50)
| Floor | Raises to BLOCK | Right | Wrong |
|---|---|---|---|
| 0.50 | 2 | 1 | 1 |
| 0.55 | 2 | 1 | 1 |
| 0.60 | 2 | 1 | 1 |
| 0.65 | 2 | 1 | 1 |
| 0.70 | 2 | 1 | 1 |
| 0.75 | 1 | 1 | 0 |
| 0.80 | 0 | 0 | 0 |
| 0.85 | 0 | 0 | 0 |
| 0.90 | 0 | 0 | 0 |
| 0.95 | 0 | 0 | 0 |

## Order sensitivity
| Rows with answers in both | Rows that change severity |
|---|---|
| 6 | 2 |

calibrate: suggested floors: change 0.75, block 0.75; net 1 against the agents on 5 labels
calibrate: order sensitivity: 2 of 6 rows change severity when the options are reversed
