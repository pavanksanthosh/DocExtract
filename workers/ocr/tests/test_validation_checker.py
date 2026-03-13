"""Unit tests for ValidationChecker."""
import pytest

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from validation_checker import ValidationChecker, ValidationResult, ValidationCheck, LineItem


class TestValidationChecker:
    """Tests for ValidationChecker class."""

    @pytest.fixture
    def checker(self):
        """Create checker with default tolerance."""
        return ValidationChecker(tolerance=0.01)

    @pytest.fixture
    def matching_line_items(self):
        """Create line items that sum to 100."""
        return [
            LineItem(description="Item 1", quantity=2, unit_price=25.0, total=50.0),
            LineItem(description="Item 2", quantity=1, unit_price=30.0, total=30.0),
            LineItem(description="Item 3", quantity=2, unit_price=10.0, total=20.0),
        ]

    @pytest.fixture
    def mismatched_line_items(self):
        """Create line items that don't sum to expected subtotal."""
        return [
            LineItem(description="Item 1", quantity=1, unit_price=50.0, total=50.0),
            LineItem(description="Item 2", quantity=1, unit_price=25.0, total=25.0),
        ]

    def test_validate_returns_validation_result(self, checker, matching_line_items):
        """Test validate returns ValidationResult."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 110.0)
        assert isinstance(result, ValidationResult)

    def test_validate_matching_line_items(self, checker, matching_line_items):
        """Test validation passes when line items sum matches subtotal."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 110.0)
        line_items_check = next((c for c in result.checks if c.name == "line_items_sum"), None)
        assert line_items_check is not None
        assert line_items_check.passed

    def test_validate_mismatched_line_items(self, checker, mismatched_line_items):
        """Test validation fails when line items sum doesn't match subtotal."""
        result = checker.validate(mismatched_line_items, 100.0, 10.0, 110.0)
        line_items_check = next((c for c in result.checks if c.name == "line_items_sum"), None)
        assert line_items_check is not None
        assert not line_items_check.passed

    def test_validate_matching_total(self, checker, matching_line_items):
        """Test validation passes when subtotal + tax = grand total."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 110.0)
        total_check = next((c for c in result.checks if c.name == "total_calculation"), None)
        assert total_check is not None
        assert total_check.passed

    def test_validate_mismatched_total(self, checker, matching_line_items):
        """Test validation fails when subtotal + tax != grand total."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 150.0)
        total_check = next((c for c in result.checks if c.name == "total_calculation"), None)
        assert total_check is not None
        assert not total_check.passed

    def test_overall_passed_when_all_pass(self, checker, matching_line_items):
        """Test overall passed is True when all checks pass."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 110.0)
        assert result.passed

    def test_overall_failed_when_any_fails(self, checker, mismatched_line_items):
        """Test overall passed is False when any check fails."""
        result = checker.validate(mismatched_line_items, 100.0, 10.0, 110.0)
        assert not result.passed

    def test_tolerance_respected(self):
        """Test validation respects tolerance setting."""
        strict_checker = ValidationChecker(tolerance=0.001)
        lenient_checker = ValidationChecker(tolerance=0.1)

        line_items = [LineItem(description="Item", quantity=1, unit_price=99.5, total=99.5)]

        strict_result = strict_checker.validate(line_items, 100.0, None, None)
        lenient_result = lenient_checker.validate(line_items, 100.0, None, None)

        strict_check = next((c for c in strict_result.checks if c.name == "line_items_sum"), None)
        lenient_check = next((c for c in lenient_result.checks if c.name == "line_items_sum"), None)

        assert not strict_check.passed
        assert lenient_check.passed

    def test_no_line_items_skips_check(self, checker):
        """Test validation skips line items check when no items."""
        result = checker.validate([], 100.0, 10.0, 110.0)
        line_items_check = next((c for c in result.checks if c.name == "line_items_sum"), None)
        assert line_items_check is None

    def test_no_subtotal_skips_line_items_check(self, checker, matching_line_items):
        """Test validation skips line items check when no subtotal."""
        result = checker.validate(matching_line_items, None, 10.0, 110.0)
        line_items_check = next((c for c in result.checks if c.name == "line_items_sum"), None)
        assert line_items_check is None

    def test_no_grand_total_skips_total_check(self, checker, matching_line_items):
        """Test validation skips total check when no grand total."""
        result = checker.validate(matching_line_items, 100.0, 10.0, None)
        total_check = next((c for c in result.checks if c.name == "total_calculation"), None)
        assert total_check is None

    def test_subtotal_only_total_check(self, checker):
        """Test total check works with subtotal only (no tax)."""
        result = checker.validate([], 100.0, None, 100.0)
        total_check = next((c for c in result.checks if c.name == "total_calculation"), None)
        assert total_check is not None
        assert total_check.passed

    def test_check_includes_expected_actual(self, checker, matching_line_items):
        """Test checks include expected and actual values."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 110.0)
        for check in result.checks:
            assert hasattr(check, 'expected')
            assert hasattr(check, 'actual')

    def test_check_includes_message(self, checker, matching_line_items):
        """Test checks include descriptive message."""
        result = checker.validate(matching_line_items, 100.0, 10.0, 110.0)
        for check in result.checks:
            assert check.message is not None
            assert len(check.message) > 0

    def test_parse_currency_value_simple(self, checker):
        """Test parsing simple currency values."""
        assert checker.parse_currency_value("100.00") == 100.0
        assert checker.parse_currency_value("1234.56") == 1234.56

    def test_parse_currency_value_with_symbol(self, checker):
        """Test parsing currency values with symbols."""
        assert checker.parse_currency_value("$100.00") == 100.0
        assert checker.parse_currency_value("€50.00") == 50.0

    def test_parse_currency_value_with_commas(self, checker):
        """Test parsing currency values with thousand separators."""
        assert checker.parse_currency_value("$1,234.56") == 1234.56
        assert checker.parse_currency_value("10,000.00") == 10000.0

    def test_parse_currency_value_invalid(self, checker):
        """Test parsing invalid currency values returns None."""
        assert checker.parse_currency_value("") is None
        assert checker.parse_currency_value(None) is None
        assert checker.parse_currency_value("abc") is None

    def test_line_item_dataclass(self):
        """Test LineItem dataclass creation."""
        item = LineItem(
            description="Test Item",
            quantity=2.0,
            unit_price=10.0,
            total=20.0
        )
        assert item.description == "Test Item"
        assert item.total == 20.0

    def test_validation_check_dataclass(self):
        """Test ValidationCheck dataclass creation."""
        check = ValidationCheck(
            name="test_check",
            passed=True,
            expected=100.0,
            actual=100.0,
            message="Test passed"
        )
        assert check.name == "test_check"
        assert check.passed

    def test_validation_result_dataclass(self):
        """Test ValidationResult dataclass creation."""
        result = ValidationResult(passed=True, checks=[])
        assert result.passed
        assert result.checks == []
