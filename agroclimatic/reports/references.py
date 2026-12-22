"""Full citations for the methods the reports use; each report lists only those it applied."""

from __future__ import annotations

from collections.abc import Iterable

from .model import Bullets, Heading

REFERENCES = {
    "brown-forsythe": "Brown MB, Forsythe AB (1974) Robust tests for the equality of variances. Journal of the "
    "American Statistical Association 69: 364–367.",
    "cohen": "Cohen J (1988) Statistical Power Analysis for the Behavioral Sciences, 2nd edn. Lawrence Erlbaum, "
    "Hillsdale, NJ.",
    "coolbear": "Coolbear P, Francis A, Grierson D (1984) The effect of low temperature pre-sowing treatment on the "
    "germination performance and membrane integrity of artificially aged tomato seeds. Journal of Experimental Botany "
    "35: 1609–1617.",
    "dickson": "Dickson A, Leaf AL, Hosner JF (1960) Quality appraisal of white spruce and white pine seedling stock "
    "in nurseries. Forestry Chronicle 36: 10–13.",
    "gomez": "Gomez KA, Gomez AA (1984) Statistical Procedures for Agricultural Research, 2nd edn. Wiley, New York.",
    "hunt": "Hunt R (1982) Plant Growth Curves: The Functional Approach to Plant Growth Analysis. Edward Arnold, London.",
    "kramer": "Kramer CY (1956) Extension of multiple range tests to group means with unequal numbers of "
    "replications. Biometrics 12: 307–310.",
    "maguire": "Maguire JD (1962) Speed of germination: aid in selection and evaluation for seedling emergence and "
    "vigor. Crop Science 2: 176–177.",
    "newcombe": "Newcombe RG (1998) Two-sided confidence intervals for the single proportion: comparison of seven "
    "methods. Statistics in Medicine 17: 857–872.",
    "olejnik": "Olejnik S, Algina J (2003) Generalized eta and omega squared statistics: measures of effect size for "
    "some common research designs. Psychological Methods 8: 434–447.",
    "piepho": "Piepho HP (2004) An algorithm for a letter-based representation of all-pairwise comparisons. Journal "
    "of Computational and Graphical Statistics 13: 456–466.",
    "ranal": "Ranal MA, Santana DG (2006) How and why to measure the germination process? Revista Brasileira de "
    "Botânica 29: 1–11.",
    "shapiro-wilk": "Shapiro SS, Wilk MB (1965) An analysis of variance test for normality (complete samples). "
    "Biometrika 52: 591–611.",
    "tukey": "Tukey JW (1949) Comparing individual means in the analysis of variance. Biometrics 5: 99–114.",
    "wilson": "Wilson EB (1927) Probable inference, the law of succession, and statistical inference. Journal of the "
    "American Statistical Association 22: 209–212.",
    "allen": "Allen RG, Pereira LS, Raes D, Smith M (1998) Crop Evapotranspiration: Guidelines for Computing Crop "
    "Water Requirements. FAO Irrigation and Drainage Paper 56. FAO, Rome.",
    "tetens": "Tetens O (1930) Über einige meteorologische Begriffe. Zeitschrift für Geophysik 6: 297–309.",
}


def reference_list(keys: Iterable[str]) -> list:
    """A References heading and the citations for `keys`, alphabetical."""
    items = sorted({REFERENCES[k] for k in keys})
    return [Heading("References"), Bullets(items)] if items else []
