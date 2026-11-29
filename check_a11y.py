import os
import re

def check_accessibility(folder):
    issues = []
    
    # Regex to extract tags
    tag_re = re.compile(r'<(img|button|a|input|select|textarea)\b([^>]*)>', re.IGNORECASE)
    
    for root, dirs, files in os.walk(folder):
        for file in files:
            if file.endswith('.html'):
                path = os.path.join(root, file)
                with open(path, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                # We'll just do some rough checks.
                for match in tag_re.finditer(content):
                    tag = match.group(1).lower()
                    attrs = match.group(2)
                    
                    if tag == 'img':
                        if 'alt=' not in attrs:
                            issues.append(f"{path}: img missing alt attribute")
                    elif tag == 'input':
                        # Ignore types like hidden, submit
                        if 'type="hidden"' in attrs or 'type="submit"' in attrs or 'type="button"' in attrs:
                            continue
                        
                        id_match = re.search(r'id=["\']([^"\']+)["\']', attrs)
                        has_aria = 'aria-label=' in attrs or 'aria-labelledby=' in attrs
                        
                        if id_match:
                            input_id = id_match.group(1)
                            # check if label for this id exists in file
                            if not re.search(rf'<label[^>]*for=["\']{input_id}["\']', content) and not has_aria:
                                # also check if it's wrapped in <label>
                                # We can't do DOM easily, just flag it as warning
                                issues.append(f"{path}: input id={input_id} might be missing label/aria")
                        else:
                            if not has_aria:
                                issues.append(f"{path}: input missing id/aria")
                                
    return issues

issues = check_accessibility('/home/ubuntu/seertify/templates')
for i in issues:
    print(i)
print(f"Total issues: {len(issues)}")
