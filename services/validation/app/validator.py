"""Invoice data validation logic."""
import structlog
from typing import Dict, Any, List, Tuple
from datetime import datetime
from decimal import Decimal

from app.config import settings

logger = structlog.get_logger()


class InvoiceValidator:
    """Validator for invoice extraction results."""
    
    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate that required fields are present.
        
        Args:
            data: Extracted invoice data
            
        Returns:
            Tuple of (is_valid, list of missing fields)
        """
        required_fields = ["invoice_number", "date", "total"]
        missing_fields = []
        
        for field in required_fields:
            if not data.get(field):
                missing_fields.append(field)
        
        is_valid = len(missing_fields) == 0
        
        if not is_valid:
            logger.warning("missing_required_fields", missing_fields=missing_fields)
        
        return is_valid, missing_fields
    
    @staticmethod
    def validate_data_types(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate data types and formats.
        
        Args:
            data: Extracted invoice data
            
        Returns:
            Tuple of (is_valid, list of validation errors)
        """
        errors = []
        
        # Validate date format
        if data.get("date"):
            try:
                if isinstance(data["date"], str):
                    datetime.strptime(data["date"], "%Y-%m-%d")
            except ValueError:
                errors.append(f"Invalid date format: {data['date']}")
        
        # Validate total is numeric
        if data.get("total"):
            try:
                float(data["total"])
            except (ValueError, TypeError):
                errors.append(f"Invalid total value: {data['total']}")
        
        # Validate line items
        if data.get("line_items"):
            for idx, item in enumerate(data["line_items"]):
                if not isinstance(item, dict):
                    errors.append(f"Line item {idx} is not a dictionary")
                    continue
                
                # Validate numeric fields in line items
                for field in ["quantity", "unit_price", "total"]:
                    if item.get(field):
                        try:
                            float(item[field])
                        except (ValueError, TypeError):
                            errors.append(f"Line item {idx}: Invalid {field} value")
        
        is_valid = len(errors) == 0
        
        if not is_valid:
            logger.warning("data_type_validation_failed", errors=errors)
        
        return is_valid, errors
    
    @staticmethod
    def validate_confidence(confidence: float) -> bool:
        """
        Validate OCR confidence meets threshold.
        
        Args:
            confidence: OCR confidence score (0.0 to 1.0)
            
        Returns:
            True if confidence meets threshold
        """
        is_valid = confidence >= settings.OCR_CONFIDENCE_THRESHOLD
        
        if not is_valid:
            logger.warning(
                "low_confidence",
                confidence=confidence,
                threshold=settings.OCR_CONFIDENCE_THRESHOLD
            )
        
        return is_valid
    
    @staticmethod
    def validate_line_items_total(data: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Validate that line items sum matches total (within tolerance).
        
        Args:
            data: Extracted invoice data
            
        Returns:
            Tuple of (is_valid, error message if invalid)
        """
        if not data.get("total") or not data.get("line_items"):
            return True, ""  # Skip validation if data is missing
        
        try:
            invoice_total = Decimal(str(data["total"]))
            
            # Calculate sum of line items
            line_items_sum = Decimal("0")
            for item in data["line_items"]:
                if item.get("total"):
                    line_items_sum += Decimal(str(item["total"]))
            
            # Calculate tolerance
            tolerance = invoice_total * Decimal(str(settings.LINE_ITEM_TOLERANCE_PERCENT / 100))
            difference = abs(invoice_total - line_items_sum)
            
            is_valid = difference <= tolerance
            
            if not is_valid:
                error_msg = f"Line items sum ({line_items_sum}) does not match total ({invoice_total}), difference: {difference}"
                logger.warning(
                    "line_items_total_mismatch",
                    invoice_total=float(invoice_total),
                    line_items_sum=float(line_items_sum),
                    difference=float(difference),
                    tolerance=float(tolerance)
                )
                return False, error_msg
            
            return True, ""
            
        except (ValueError, TypeError, Exception) as e:
            error_msg = f"Error validating line items total: {str(e)}"
            logger.error("line_items_validation_error", error=str(e))
            return False, error_msg
    
    @staticmethod
    def validate_invoice_data(
        data: Dict[str, Any],
        confidence: float
    ) -> Tuple[bool, List[str]]:
        """
        Perform complete validation of invoice data.
        
        Args:
            data: Extracted invoice data
            confidence: OCR confidence score
            
        Returns:
            Tuple of (is_valid, list of validation errors)
        """
        all_errors = []
        
        # Validate confidence
        if not InvoiceValidator.validate_confidence(confidence):
            all_errors.append(f"OCR confidence {confidence} below threshold {settings.OCR_CONFIDENCE_THRESHOLD}")
        
        # Validate required fields
        fields_valid, missing_fields = InvoiceValidator.validate_required_fields(data)
        if not fields_valid:
            all_errors.append(f"Missing required fields: {', '.join(missing_fields)}")
        
        # Validate data types
        types_valid, type_errors = InvoiceValidator.validate_data_types(data)
        if not types_valid:
            all_errors.extend(type_errors)
        
        # Validate line items total
        total_valid, total_error = InvoiceValidator.validate_line_items_total(data)
        if not total_valid:
            all_errors.append(total_error)
        
        is_valid = len(all_errors) == 0
        
        return is_valid, all_errors
