"""Number formatting utilities for handling large numbers in crypto agent responses."""

import json
from typing import Any, Dict, List, Union, Tuple
from decimal import Decimal, InvalidOperation
from copy import deepcopy


def add_commas(number: Union[int, float, str]) -> str:
    """
    Format a number with commas as thousand separators.
    
    Args:
        number: The number to format
        
    Returns:
        String with comma-separated number
    """
    try:
        # Handle scientific notation and ensure we work with the full number
        if isinstance(number, str):
            number = float(number)
        
        # Handle very large numbers that might be in scientific notation
        if number >= 1e15:  # For numbers >= 1 quadrillion
            # Use Decimal for precise handling of very large numbers
            decimal_num = Decimal(str(number))
            formatted = f"{decimal_num:,.2f}"
        else:
            # For smaller numbers, regular formatting is fine
            if number >= 1:
                formatted = f"{number:,.2f}"
            else:
                # For small decimals (like prices < $1)
                formatted = f"{number:.6f}".rstrip('0').rstrip('.')
        
        return formatted
    except (ValueError, InvalidOperation):
        return str(number)


def number_to_words(number: Union[int, float, str]) -> str:
    """
    Convert a number to human-readable format with words (trillion, billion, etc.).
    
    Args:
        number: The number to convert
        
    Returns:
        Human-readable string with magnitude words
    """
    try:
        if isinstance(number, str):
            number = float(number)
        
        # Handle negative numbers
        if number < 0:
            return "-" + number_to_words(abs(number))
        
        # Define magnitude thresholds
        magnitudes = [
            (1e15, "quadrillion"),
            (1e12, "trillion"),
            (1e9, "billion"),
            (1e6, "million"),
            (1e3, "thousand")
        ]
        
        # For very small numbers (< 0.01)
        if 0 < number < 0.01:
            return f"{number:.6f}".rstrip('0').rstrip('.')
        
        # For numbers less than 1000
        if number < 1000:
            if number < 1:
                return f"{number:.4f}".rstrip('0').rstrip('.')
            elif number == int(number):
                return str(int(number))
            else:
                return f"{number:.2f}".rstrip('0').rstrip('.')
        
        # Find appropriate magnitude
        for threshold, word in magnitudes:
            if number >= threshold:
                value = number / threshold
                if value == int(value):
                    return f"{int(value)} {word}"
                else:
                    # Use appropriate decimal places based on magnitude
                    if value >= 100:
                        return f"{value:.1f} {word}"
                    else:
                        return f"{value:.2f} {word}"
        
        # Fallback for numbers between 0 and 1000 (shouldn't reach here)
        return f"{number:.2f}"
        
    except (ValueError, InvalidOperation):
        return str(number)


def format_percentage(number: Union[int, float, str]) -> str:
    """Format percentage values appropriately."""
    try:
        if isinstance(number, str):
            number = float(number)
        return f"{number:.2f}%"
    except ValueError:
        return str(number)


def get_magnitude_descriptor(number: Union[int, float]) -> str:
    """Get the magnitude descriptor for a number."""
    try:
        num = float(number)
        if num >= 1e15:
            return "quadrillion"
        elif num >= 1e12:
            return "trillion"
        elif num >= 1e9:
            return "billion"
        elif num >= 1e6:
            return "million"
        elif num >= 1e3:
            return "thousand"
        else:
            return "units"
    except:
        return "unknown"


def process_tool_result(tool_result: Union[Dict, str]) -> Dict[str, Any]:
    """
    Process a tool result JSON and add formatted versions of all numeric fields.
    
    Args:
        tool_result: The tool result as a dictionary or JSON string
        
    Returns:
        Enhanced tool result with formatted numeric fields
    """
    # Handle string input
    if isinstance(tool_result, str):
        try:
            tool_result = json.loads(tool_result)
        except json.JSONDecodeError:
            return {"error": "Invalid JSON input"}
    
    # Create a deep copy to avoid modifying the original
    result = deepcopy(tool_result)
    
    # Process the result based on its structure
    if isinstance(result, dict):
        # Handle the standard tool result format
        if "success" in result and "response" in result:
            if result.get("success") and result.get("response"):
                result["response"] = _process_data_structure(result["response"])
        else:
            # Direct data structure
            result = _process_data_structure(result)
    
    return result


def _process_data_structure(data: Any, context_path: List[str] = None) -> Any:
    """
    Recursively process a data structure to add formatted versions of numbers.
    
    Args:
        data: The data structure to process
        context_path: Current path in the data structure for context
        
    Returns:
        Enhanced data structure
    """
    if context_path is None:
        context_path = []
    
    if isinstance(data, dict):
        result = {}
        for key, value in data.items():
            new_path = context_path + [key]
            
            # Check if this is a numeric field that needs formatting
            if _is_numeric_field(key) and isinstance(value, (int, float)) and value is not None:
                # result[key] = value
                
                # Add formatted versions
                comma_format = add_commas(value)
                word_format = number_to_words(value)
                
                result[f"{key}_comma"] = comma_format
                result[f"{key}_words"] = word_format

                # Add magnitude for large numbers
                # if abs(value) >= 1e6:
                #     result[f"{key}_magnitude"] = get_magnitude_descriptor(value)

            elif key == "prices" or key == "market_caps" or key == "total_volumes":
                # Special handling for time series data
                result[key] = _process_time_series(value, key)
            else:
                # Recursive processing
                result[key] = _process_data_structure(value, new_path)
        
        return result
    
    elif isinstance(data, list):
        # Process each item in the list
        return [_process_data_structure(item, context_path) for item in data]
    
    elif isinstance(data, tuple) and len(data) == 2:
        # Handle time series tuples (timestamp, value)
        timestamp, value = data
        if isinstance(value, (int, float)):
            return {
                "timestamp": timestamp,
                "value": value,
                "value_comma": add_commas(value),
                "value_words": number_to_words(value),
                "value_magnitude": get_magnitude_descriptor(value) if abs(value) >= 1e6 else None
            }
        return data
    
    else:
        # Return as-is for other types
        return data


def _process_time_series(data: List[Tuple], field_name: str) -> List[Dict]:
    """Process time series data with proper formatting."""
    if not isinstance(data, list):
        return data
    
    processed = []
    for item in data:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            timestamp, value = item
            if isinstance(value, (int, float)):
                entry = {
                    "timestamp": timestamp,
                    "value": value,
                    "value_comma": add_commas(value),
                    "value_words": number_to_words(value)
                }
                if abs(value) >= 1e6:
                    entry["value_magnitude"] = get_magnitude_descriptor(value)
                processed.append(entry)
            else:
                processed.append({"timestamp": timestamp, "value": value})
        else:
            processed.append(item)
    
    return processed


def _is_numeric_field(field_name: str) -> bool:
    """Check if a field name indicates it should contain numeric data."""
    numeric_indicators = [
        # Market cap related (billions/trillions)
        "market_cap",
        "fully_diluted_valuation",
        "fdv",
        "mcap",
        
        # Volume related (millions/billions)
        "volume",
        "total_volume",
        "volume_24h",
        "vol",
        
        # Supply related (can be millions/billions)
        "circulating_supply",
        "total_supply",
        "max_supply",
        "supply",
        
        # DeFi/Liquidity (millions/billions)
        "total_value_locked",
        "tvl",
        "liquidity",
        "total_liquidity",
        
        # Developer/Social metrics (can be large)
        "total_issues",
        "closed_issues",
        "subscribers",
        "forks",
        "stars",
        "watchers",
        
        # Other potentially large values
        "staked_value",
        "bonded_value",
        "total_staked",
        "total_deposits",
        "total_borrowed",
        "reserves"
    ]
    
    field_lower = field_name.lower()
    return any(indicator in field_lower for indicator in numeric_indicators)


# Example usage and testing
def test_process_tool_result():
    """Test the tool result processing with various examples."""
    
    # Example 1: cg_fetch_data result
    example1 = {
        "success": True,
        "response": {
            "bitcoin": [
                {
                    "price": 103695.69127704465,
                    "timestamp": "2025-06-06T11:03:44.571000+00:00",
                    "market_cap": 2060964437872.75,
                    "volume": 44806938127.18324
                }
            ]
        }
    }
    
    # Example 2: cg_price result
    example2 = {
        "success": True,
        "response": {
            "polygon-ecosystem-token": {
                "usd": {
                    "price": 0.214961,
                    "market_cap": 154812358932.83548,
                    "volume_24h": 41386124093.560486,
                    "change_24h": -0.99832,
                    "last_updated_at": None
                }
            }
        }
    }
    
    # Example 3: cg_coin_chart_range result
    example3 = {
        "success": True,
        "response": {
            "prices": [
                ("2025-06-07T00:00:00+00:00", 148.27289869882955),
                ("2025-06-08T00:00:00+00:00", 150.07536034230216),
                ("2025-06-09T00:00:00+00:00", 152.50446458828966)
            ],
            "market_caps": [
                ("2025-06-07T00:00:00+00:00", 77715710807.20976),
                ("2025-06-08T00:00:00+00:00", 78768382382.38567),
                ("2025-06-09T00:00:00+00:00", 80043272922.8385)
            ]
        }
    }
    
    print("Testing Tool Result Processing\n" + "="*50 + "\n")
    
    for i, example in enumerate([example1, example2, example3], 1):
        print(f"Example {i}:")
        processed = process_tool_result(example)
        print(json.dumps(processed, indent=2))
        print("\n" + "-"*50 + "\n")


if __name__ == "__main__":
    # Run tests
    test_process_tool_result()
    
    # Example of direct usage
    tool_result = {
        "success": True,
        "response": {
        'prices': [
        ('2025-06-07T00:00:00+00:00', 148.27289869882955), 
        ('2025-06-08T00:00:00+00:00', 150.07536034230216), 
        ('2025-06-09T00:00:00+00:00', 152.50446458828966)
    ], 
    'market_caps': [
        ('2025-06-07T00:00:00+00:00', 77715710807.20976), 
        ('2025-06-08T00:00:00+00:00', 78768382382.38567), 
        ('2025-06-09T00:00:00+00:00', 80043272922.8385)
    ], 
    'total_volumes': [
        ('2025-06-07T00:00:00+00:00', 3081994292.815606), 
        ('2025-06-08T00:00:00+00:00', 2061571442.4994385), 
        ('2025-06-09T00:00:00+00:00', 2132215310.9007103)
    ]
        }
    }
    
    processed = process_tool_result(tool_result)
    print("\nDirect Usage Example:")
    print(json.dumps(processed, indent=2))