"""Validation checker for extracted invoice data."""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from config import settings


@dataclass
class LineItem:
    """Line item from invoice."""
    description: str
    quantity: Optional[float]
    unit_price: Optional[float]
    total: Optional[float]


@dataclass
class ValidationCheck:
    """Individual validation check result."""
    name: str
    passed: bool
    expected: Optional[float]
    actual: Optional[float]
    message: str


@dataclass
class ValidationResult:
    """Validation check results."""
    passed: bool
    checks: List[ValidationCheck] = field(default_factory=list)


class ValidationChecker:
    """Validate extracted invoice data."""

    def __init__(self, tolerance: float = None):
        """
        Initialize validation checker.

        Args:
            tolerance: Tolerance for arithmetic comparisons (default from config)
        """
        self.tolerance = tolerance if tolerance is not None else settings.VALIDATION_TOLERANCE

    def validate(
        self,
        line_items: List[LineItem],
        subtotal: Optional[float],
        tax: Optional[float],
        grand_total: Optional[float]
    ) -> ValidationResult:
        """
        Perform validation checks on extracted invoice data.

        Checks:
        1. Sum of line items ≈ subtotal
        2. Subtotal + tax ≈ grand total

        Args:
            line_items: List of extracted line items
            subtotal: Extracted subtotal value
            tax: Extracted tax value
            grand_total: Extracted grand total value

        Returns:
            ValidationResult with passed flag and check details
        """
        checks = []

        line_items_check = self._validate_line_items_sum(line_items, subtotal)
        if line_items_check:
            checks.append(line_items_check)

        total_check = self._validate_total_calculation(subtotal, tax, grand_total)
        if total_check:
            checks.append(total_check)

        all_passed = all(check.passed for check in checks) if checks else True

        return ValidationResult(
            passed=all_passed,
            checks=checks
        )

    def _validate_line_items_sum(
        self,
        line_items: List[LineItem],
        subtotal: Optional[float]
    ) -> Optional[ValidationCheck]:
        """Validate that sum of line items equals subtotal."""
        if not line_items or subtotal is None:
            return None

        line_totals = [item.total for item in line_items if item.total is not None]

        if not line_totals:
            return ValidationCheck(
                name="line_items_sum",
                passed=False,
                expected=subtotal,
                actual=None,
                message="No line item totals available for validation"
            )

        calculated_sum = sum(line_totals)
        difference = abs(calculated_sum - subtotal)
        relative_tolerance = max(self.tolerance * subtotal, 0.01)

        passed = difference <= relative_tolerance

        return ValidationCheck(
            name="line_items_sum",
            passed=passed,
            expected=subtotal,
            actual=round(calculated_sum, 2),
            message=f"Line items sum {'matches' if passed else 'does not match'} subtotal "
                    f"(diff: {round(difference, 2)})"
        )

    def _validate_total_calculation(
        self,
        subtotal: Optional[float],
        tax: Optional[float],
        grand_total: Optional[float]
    ) -> Optional[ValidationCheck]:
        """Validate that subtotal + tax equals grand total."""
        if grand_total is None:
            return None

        if subtotal is None and tax is None:
            return None

        if subtotal is not None and tax is not None:
            calculated_total = subtotal + tax
        elif subtotal is not None:
            calculated_total = subtotal
        else:
            return None

        difference = abs(calculated_total - grand_total)
        relative_tolerance = max(self.tolerance * grand_total, 0.01)

        passed = difference <= relative_tolerance

        return ValidationCheck(
            name="total_calculation",
            passed=passed,
            expected=grand_total,
            actual=round(calculated_total, 2),
            message=f"Calculated total {'matches' if passed else 'does not match'} grand total "
                    f"(diff: {round(difference, 2)})"
        )

    @staticmethod
    def parse_currency_value(text: str) -> Optional[float]:
        """
        Parse a currency string to float.

        Args:
            text: Currency string (e.g., "$1,234.56", "1234.56", "€100")

        Returns:
            Parsed float value or None if parsing fails
        """
        if not text:
            return None

        cleaned = re.sub(r'[^\d.,\-]', '', text)
        cleaned = cleaned.replace(',', '')

        try:
            return float(cleaned)
        except ValueError:
            return None
