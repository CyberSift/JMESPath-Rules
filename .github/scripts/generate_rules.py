#!/usr/bin/env python3
"""
Generate rules.json catalog from rule files in the repository.
This script scans the rules directory and creates a searchable catalog.
"""

import json
import os
import glob
import re
import subprocess
from pathlib import Path


def parse_git_history(output):
    """Parse Git log output into history entries."""
    history = []
    for line in output.splitlines():
        try:
            commit, date, message = line.split("\x1f", 2)
        except ValueError:
            continue
        history.append({
            "commit": commit,
            "date": date,
            "message": message
        })
    return history


def get_file_history(file_path):
    """Return all Git commits that changed a rule file."""
    try:
        result = subprocess.run(
            [
                "git",
                "log",
                "--format=%H%x1f%cI%x1f%s",
                "--",
                file_path
            ],
            check=True,
            capture_output=True,
            text=True
        )
        return parse_git_history(result.stdout)
    except (subprocess.CalledProcessError, OSError):
        return []


def get_rule_history(file_path, start_line, end_line):
    """Return Git commits that changed a rule's current line range."""
    try:
        result = subprocess.run(
            [
                "git",
                "log",
                "-L",
                f"{start_line},{end_line}:{file_path}",
                "--format=%H%x1f%cI%x1f%s",
                "--no-patch"
            ],
            check=True,
            capture_output=True,
            text=True
        )
        return parse_git_history(result.stdout)
    except (subprocess.CalledProcessError, OSError):
        return []


def get_rule_line_ranges(content, rules_list):
    """Find each rule object's line range in the current JSON file."""
    lines = content.splitlines()
    starts = []
    search_position = 0

    for rule in rules_list:
        rule_name = rule.get("title") or rule.get("name")
        if not rule_name:
            starts.append(None)
            continue

        quoted_name = re.escape(json.dumps(rule_name))
        pattern = re.compile(
            rf'"(?:name|title)"\s*:\s*{quoted_name}'
        )
        match = pattern.search(content, search_position)
        if not match:
            starts.append(None)
            continue

        start_line = content.count("\n", 0, match.start()) + 1
        starts.append(start_line)
        search_position = match.end()

    ranges = []
    for index, start_line in enumerate(starts):
        if start_line is None:
            ranges.append(None)
            continue
        end_line = (
            starts[index + 1] - 1
            if index + 1 < len(starts) and starts[index + 1] is not None
            else len(lines)
        )
        ranges.append((start_line, end_line))

    return ranges


def get_rule_id(file_path, rule_index, rule_name):
    """Create a stable, URL-friendly rule identifier."""
    slug = "".join(
        character.lower() if character.isalnum() else "-"
        for character in rule_name
    )
    slug = "-".join(filter(None, slug.split("-")))
    source = f"{file_path}:{rule_index}"
    suffix = 2166136261
    for character in source:
        suffix ^= ord(character)
        suffix = (suffix * 16777619) & 0xffffffff
    return f"{slug or 'rule'}-{suffix:08x}"


def extract_rule_metadata(file_path):
    """Extract metadata from a rule file."""
    try:
        with open(file_path, 'r') as f:
            content = f.read()
        
        # Parse JSON
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            print(f"Invalid JSON in {file_path}")
            return None
        
        # Handle both single object and array of objects
        rules_list = data if isinstance(data, list) else [data]
        
        # Determine severity and rule_type from directory structure
        path_parts = file_path.split(os.sep)
        rule_type = "detection"
        
        if "detection" in path_parts:
            rule_type = "detection"
        elif "filtering" in path_parts:
            rule_type = "filtering"
        
        file_history = get_file_history(file_path)
        line_ranges = get_rule_line_ranges(content, rules_list)

        # Extract metadata from each rule in the file
        extracted_rules = []
        for idx, rule in enumerate(rules_list):
            if not isinstance(rule, dict):
                continue
            
            # Get severity from rule or directory
            severity = rule.get("severity", "info")
            
            # For filtering rules, default to info if not specified
            if rule_type == "filtering" and severity not in ["high", "medium", "low", "info"]:
                severity = "info"
                
            expression = rule.get("expression", "")
            rule_name = rule.get("title") or rule.get("name") or Path(file_path).stem
            line_range = line_ranges[idx]
            history = (
                get_rule_history(file_path, *line_range)
                if line_range
                else file_history
            )
            tuned_at = history[0]["date"] if history else None
            metadata = {
                "name": rule_name,
                "id": get_rule_id(file_path, idx, rule_name),
                "type": rule_type,
                "severity": severity,
                "description": rule.get("description") or "",
                "expression": expression,
                "version": rule.get("version") or "1.0",
                "path": file_path.replace(os.sep, "/"),
                "reference": rule.get("reference") or "",
                "log_source": rule.get("type") or Path(file_path).stem,
                "tuned_at": rule.get("tuned_at") or tuned_at,
                "history": rule.get("history") or history
            }
            extracted_rules.append(metadata)
        
        return extracted_rules
    except Exception as e:
        print(f"Error processing {file_path}: {e}")
        return None


def generate_rules_catalog():
    """Scan rules directory and generate catalog."""
    rules = []
    
    # Find all rule files
    detection_files = glob.glob("rules/detection/**/*.json", recursive=True)
    filtering_files = glob.glob("rules/filtering/**/*.json", recursive=True)
    
    all_files = sorted(detection_files + filtering_files)
    
    for file_path in all_files:
        extracted = extract_rule_metadata(file_path)
        if extracted:
            rules.extend(extracted)
    
    return rules


def main():
    """Main entry point."""
    rules = generate_rules_catalog()
    
    # Ensure docs directory exists
    os.makedirs("docs", exist_ok=True)
    
    # Write catalog
    with open("docs/rules.json", "w") as f:
        json.dump(rules, f, indent=2)
    
    print(f"Generated catalog with {len(rules)} rules")
    print("Catalog saved to docs/rules.json")


if __name__ == "__main__":
    main()
