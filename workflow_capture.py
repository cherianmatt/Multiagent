import os
import json
import time
from playwright.sync_api import sync_playwright
from pathlib import Path
from groq import Groq
from dotenv import load_dotenv


# Groq API Configuration
load_dotenv()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")  
client = Groq(api_key=GROQ_API_KEY)


def show_all_fields(page):
    #Show every input field on the page with all their attributes
    print(f"\n{'='*60}")
    print("ANALYZING ALL INPUT FIELDS ON PAGE")
    print(f"{'='*60}")
   
    fields = page.evaluate("""
        () => {
            const inputs = document.querySelectorAll('input, textarea, [contenteditable="true"]');
            return Array.from(inputs).map((el, index) => {
                const rect = el.getBoundingClientRect();
                return {
                    index: index,
                    tag: el.tagName,
                    type: el.type || 'text',
                    placeholder: el.placeholder || '',
                    name: el.name || '',
                    id: el.id || '',
                    ariaLabel: el.getAttribute('aria-label') || '',
                    value: el.value || '',
                    visible: rect.width > 0 && rect.height > 0,
                    x: Math.round(rect.x),
                    y: Math.round(rect.y),
                    width: Math.round(rect.width),
                    height: Math.round(rect.height)
                };
            });
        }
    """)
   
    visible_fields = [f for f in fields if f['visible']]
   
    print(f"\nFound {len(fields)} total fields ({len(visible_fields)} visible)\n")
   
    for field in visible_fields:
        print(f"Field #{field['index']}:")
        print(f"  Tag: {field['tag']}")
        print(f"  Type: {field['type']}")
        print(f"  Placeholder: '{field['placeholder']}'")
        print(f"  Name: '{field['name']}'")
        print(f"  ID: '{field['id']}'")
        print(f"  Aria-label: '{field['ariaLabel']}'")
        print(f"  Position: ({field['x']}, {field['y']}) Size: {field['width']}x{field['height']}")
        print()
   
    return visible_fields




def get_page_summary(page):
    #Get a summary of all interactive elements on the page with element indexing
    elements = page.evaluate("""
        () => {
            const result = {
                title: document.title,
                headings: [],
                clickableElements: [],
                searchInputs: [],
                other_inputs: []
            };
           
            let clickableIndex = 0;
           
            // Get headings
            document.querySelectorAll('h1, h2, h3').forEach(el => {
                if (el.innerText && el.innerText.length < 100) {
                    result.headings.push(el.innerText.trim().substring(0, 50));
                }
            });
           
            // Get ALL clickable elements (buttons, links, divs with click handlers, aria-button roles)
            const clickableSelectors = 'button, a[href], [role="button"], [role="link"], [role="menuitem"], [role="tab"], [onclick]';
            document.querySelectorAll(clickableSelectors).forEach(el => {
                const rect = el.getBoundingClientRect();
                if (rect.width > 0 && rect.height > 0 && el.offsetParent !== null) {
                    let text = (el.innerText || el.getAttribute('aria-label') || el.title || '').trim();
                    text = text.substring(0, 60);
                   
                    if (text) {
                        result.clickableElements.push({
                            index: clickableIndex++,
                            text: text,
                            tag: el.tagName.toLowerCase(),
                            role: el.getAttribute('role') || 'none',
                            ariaLabel: el.getAttribute('aria-label') || '',
                            title: el.title || ''
                        });
                    }
                }
            });
           
            // Get search/input fields
            document.querySelectorAll('input, textarea').forEach(el => {
                const rect = el.getBoundingClientRect();
                if (rect.width > 0 && rect.height > 0 && el.offsetParent !== null) {
                    const fieldType = el.getAttribute('type') || 'text';
                    const placeholder = el.getAttribute('placeholder') || '';
                    const name = el.name || '';
                    const ariaLabel = el.getAttribute('aria-label') || '';
                   
                    const fieldInfo = {
                        type: fieldType,
                        placeholder: placeholder,
                        name: name,
                        ariaLabel: ariaLabel
                    };
                   
                    // Categorize
                    if (fieldType === 'search' || placeholder.toLowerCase().includes('search') || name.toLowerCase().includes('search')) {
                        result.searchInputs.push(fieldInfo);
                    } else {
                        result.other_inputs.push(fieldInfo);
                    }
                }
            });
           
            return result;
        }
    """)
    return elements




def get_next_action_groq(task, page_summary, current_url, step_number, previous_actions):
    # Build action history for context
    action_history = "\n".join([f"Step {i}: {a}" for i, a in enumerate(previous_actions[-3:], 1)])
    
    # Format clickable elements for display
    clickable_text = ""
    for elem in page_summary.get('clickableElements', [])[:15]:  # Limit to 15 elements
        clickable_text += f"  [{elem['index']}] {elem['text']} (tag: {elem['tag']}, role: {elem['role']})\n"
   
    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{
                "role": "user",
                "content": f"""
You are an AI assistant helping automate web tasks. Analyze the current page and determine the NEXT action.

TASK: {task}
STEP: {step_number + 1}
URL: {current_url}

PAGE SUMMARY:
- Title: {page_summary.get('title', 'N/A')}
- Headings: {', '.join(page_summary.get('headings', [])[:5])}

CLICKABLE ELEMENTS (use index number to click):
{clickable_text if clickable_text else "No clickable elements found"}

- Search Inputs: {json.dumps(page_summary.get('searchInputs', []), indent=2)}
- Other Inputs: {json.dumps(page_summary.get('other_inputs', []), indent=2)}

PREVIOUS ACTIONS:
{action_history if action_history else "None yet"}

INSTRUCTIONS:
Return ONLY one of these formats:

1. To click a button/link by INDEX (PREFERRED):
   CLICK:<index_number>
   Examples:
   - CLICK:0
   - CLICK:3
   - CLICK:12

2. To type in a field (for search, input, etc):
   TYPE:<field_identifier>:<value_to_type>
   Examples:
   - TYPE:search:python tutorial
   - TYPE:Search box:machine learning
   - TYPE:email:user@example.com

3. When task is complete:
   DONE

4. For scrolling to see more content:
   SCROLL:down
   or SCROLL:up

5. For pressing Enter/Return:
   PRESS:Enter

IMPORTANT: Use element indices [0], [1], [2], etc. when clicking. This is more reliable than text matching.
                """
            }],
            max_tokens=300,
            temperature=0.3
        )
       
        return response.choices[0].message.content.strip()
       
    except Exception as e:
        print(f"Groq error: {e}")
        return "DONE"


def capture_ui_state(page, step, output_dir):
    #Capture current UI state
    # Wait for page to stabilize
    try:
        page.wait_for_load_state('networkidle', timeout=5000)
    except:
        page.wait_for_timeout(2000)
   
    # Take screenshot
    screenshot_path = output_dir / f"step_{step:02d}.png"
    page.screenshot(path=str(screenshot_path), full_page=True)
   
    # Get page summary
    page_summary = get_page_summary(page)
   
    return {
        'screenshot': str(screenshot_path),
        'url': page.url,
        'page_summary': page_summary
    }




def detect_loop(action_history, window_size=5):
    #Check if we're in a repeating loop of actions
    if len(action_history) < window_size * 2:
        return False
   
    recent = action_history[-window_size:]
    previous = action_history[-window_size*2:-window_size]
   
    # Check if recent actions match previous actions
    if recent == previous:
        print(f"LOOP DETECTED: Last {window_size} actions repeat!")
        return True
   
    # Check if we're doing the same action repeatedly (stricter: 6+ times)
    last_action = action_history[-1]
    same_count = sum(1 for a in action_history[-12:] if a == last_action)
    if same_count >= 6:
        print(f"LOOP DETECTED: Action '{last_action}' repeated {same_count} times!")
        return True
    
    # Check for alternating pattern (A->B->A->B...)
    if len(action_history) >= 6:
        last_two = action_history[-2:]
        prev_two = action_history[-4:-2]
        if last_two == prev_two and last_two[0] != last_two[1]:
            alt_count = sum(1 for i in range(len(action_history)-6, len(action_history)-1) 
                           if action_history[i] == action_history[i+2])
            if alt_count >= 3:
                print(f"LOOP DETECTED: Alternating pattern {last_two[0]} <-> {last_two[1]}")
                return True
   
    return False




def detect_page_change(prev_url, current_url, prev_screenshot, current_screenshot):
    #Check if page has actually changed
    # URL changed
    if prev_url != current_url:
        print("Page changed: Different URL")
        return True
   
    # For now, just check URL. Screenshot comparison would be too expensive
    # In production, you could use image hashing
    return False




def execute_action(page, action):
    #Execute action 
    action = action.strip()
    executed_description = None
   
    # Check if done
    if action.upper() == "DONE":
        return "done", None, "Task completed"
   
    # Handle typing
    if action.upper().startswith("TYPE:"):
        parts = action.split(":", 2)
        if len(parts) >= 3:
            field_hint = parts[1].strip()
            value = parts[2].strip()
           
            print(f"\nTyping '{value}' into field '{field_hint}'")
            success = smart_type_in_field(page, field_hint, value)
            executed_description = f"Typed '{value}' in field '{field_hint}'"
            return ("typed" if success else "failed"), action, executed_description
   
    # Handle clicking
    elif action.upper().startswith("CLICK:"):
        button_text = action[6:].strip()
        print(f"\nClicking: '{button_text}'")
        success, element_name = smart_click(page, button_text)
        page.wait_for_timeout(1500)
        executed_description = f"Clicked '{element_name}'" if element_name else f"Clicked '{button_text}'"
        return ("clicked" if success else "failed"), action, executed_description
   
    # Handle scrolling
    elif action.upper().startswith("SCROLL:"):
        direction = action[7:].strip().lower()
        print(f"\nScrolling {direction}")
        scroll_page(page, direction)
        page.wait_for_timeout(1500)
        executed_description = f"Scrolled {direction}"
        return "scrolled", action, executed_description
   
    # Handle pressing Enter
    elif action.upper().startswith("PRESS:"):
        key = action[6:].strip()
        print(f"\nPressing: {key}")
        page.keyboard.press(key.lower())
        page.wait_for_timeout(1500)
        executed_description = f"Pressed {key}"
        return "pressed", action, executed_description
   
    return "unknown", action, None




def smart_type_in_field(page, field_hint, value):
    #Find and type in the best matching field
    fields = page.evaluate("""
        () => {
            const inputs = document.querySelectorAll('input, textarea');
            return Array.from(inputs)
                .filter(el => {
                    const rect = el.getBoundingClientRect();
                    return rect.width > 0 && rect.height > 0 && el.offsetParent !== null;
                })
                .map(el => ({
                    tag: el.tagName,
                    type: el.type || 'text',
                    placeholder: el.placeholder || '',
                    name: el.name || '',
                    id: el.id || '',
                    ariaLabel: el.getAttribute('aria-label') || '',
                    y: Math.round(el.getBoundingClientRect().y)
                }));
        }
    """)
   
    if not fields:
        print("No input fields found")
        return False
   
    # Score fields
    def score_field(field):
        score = 0
        hint_lower = field_hint.lower()
       
        for attr in ['placeholder', 'ariaLabel', 'name']:
            attr_val = field.get(attr, '').lower()
            if attr_val:
                if hint_lower in attr_val:
                    score += 10
                if hint_lower == attr_val:
                    score += 30
       
        if field['y'] < 500:
            score += 2
        return score
   
    scored = [(f, score_field(f)) for f in fields]
    scored.sort(key=lambda x: x[1], reverse=True)
   
    # Try best matches
    for field, score in scored:
        if score == 0 and scored[0][1] > 0:
            continue
       
        # Try different selectors
        selectors = []
        if field['placeholder']:
            selectors.append(f'input[placeholder="{field["placeholder"]}"]')
        if field['name']:
            selectors.append(f'input[name="{field["name"]}"]')
        if field['id']:
            selectors.append(f'#{field["id"]}')
        if field['ariaLabel']:
            selectors.append(f'input[aria-label="{field["ariaLabel"]}"]')
       
        for selector in selectors:
            try:
                elem = page.locator(selector).first
                elem.click(timeout=3000)
                page.wait_for_timeout(300)
                elem.fill("")
                page.wait_for_timeout(200)
                elem.type(value, delay=50)
                page.wait_for_timeout(500)
                print(f"Successfully typed in field")
                return True
            except:
                pass
   
    print(f"Could not type in any field")
    return False




def smart_click(page, click_target):
    #Click by index (preferred) or by text (fallback)
    clicked_element_info = None
    
    # Try index-based click first
    if click_target.isdigit():
        index = int(click_target)
        try:
            element_info = page.evaluate(f"""
                () => {{
                    let clickableIndex = 0;
                    const clickableSelectors = 'button, a[href], [role="button"], [role="link"], [role="menuitem"], [role="tab"], [onclick]';
                    const allElements = Array.from(document.querySelectorAll(clickableSelectors)).filter(el => {{
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0 && el.offsetParent !== null;
                    }});
                   
                    if ({index} < allElements.length) {{
                        const elem = allElements[{index}];
                        elem.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
                        return {{
                            text: (elem.innerText || elem.getAttribute('aria-label') || elem.title || '').trim().substring(0, 60),
                            tag: elem.tagName.toLowerCase(),
                            found: true
                        }};
                    }}
                    return {{ found: false }};
                }}
            """)
           
            if element_info.get('found'):
                clicked_element_info = element_info
                # Now click it
                page.evaluate(f"""
                    () => {{
                        let clickableIndex = 0;
                        const clickableSelectors = 'button, a[href], [role="button"], [role="link"], [role="menuitem"], [role="tab"], [onclick]';
                        const allElements = Array.from(document.querySelectorAll(clickableSelectors)).filter(el => {{
                            const rect = el.getBoundingClientRect();
                            return rect.width > 0 && rect.height > 0 && el.offsetParent !== null;
                        }});
                       
                        if ({index} < allElements.length) {{
                            allElements[{index}].click();
                        }}
                    }}
                """)
                element_text = clicked_element_info['text'] or clicked_element_info['tag']
                print(f"Clicked element at index {index}: '{element_text}'")
                return True, element_text
        except Exception as e:
            print(f"Index click failed: {e}")
    
    # Fallback to text-based click
    strategies = [
        f'text="{click_target}"',
        f'text=/{click_target}/i',
        f'button:has-text("{click_target}")',
        f'a:has-text("{click_target}")',
        f'[role="button"]:has-text("{click_target}")',
        f'div:has-text("{click_target}")',
    ]
   
    for selector in strategies:
        try:
            page.click(selector, timeout=5000)
            print(f"Clicked: '{click_target}'")
            return True, click_target
        except:
            pass
   
    print(f"Could not click '{click_target}'")
    return False, None


def scroll_page(page, direction):
    #Scroll the page
    try:
        if direction == "down":
            page.evaluate("() => window.scrollBy(0, 500)")
        elif direction == "up":
            page.evaluate("() => window.scrollBy(0, -500)")
        print(f"Scrolled {direction}")
        return True
    except Exception as e:
        print(f"Scroll failed: {e}")
        return False




def capture_workflow(url, task, app_name, task_name, max_steps=15):
    #Main workflow capture function
    action_history = []
    url_history = []
    output_dir = Path("workflows") / app_name / task_name.replace(" ", "_")
    output_dir.mkdir(parents=True, exist_ok=True)
   
    workflow_data = {
        'app': app_name,
        'task': task,
        'url': url,
        'steps': []
    }
   
    print(f"\n{'='*60}")
    print(f"Capturing: {task}")
    print(f"{'='*60}\n")
   
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=600)
        page = browser.new_page()
        page.goto(url)
       
        print("Waiting for page load and user interaction...")
        time.sleep(15)
       
        consecutive_failures = 0
        consecutive_same_page = 0
       
        for step in range(max_steps):
            print(f"\n{'─'*60}")
            print(f"STEP {step + 1}/{max_steps}")
            print(f"{'─'*60}")
           
            # Capture state
            state = capture_ui_state(page, step, output_dir)
            current_url = state['url']
            print(f"URL: {current_url}")
           
            # Track URL changes
            url_history.append(current_url)
           
            # Check if stuck on same page
            if len(url_history) > 2:
                recent_urls = url_history[-5:]
                if all(u == recent_urls[0] for u in recent_urls):
                    consecutive_same_page += 1
                    print(f"Same page for {consecutive_same_page} steps")
                else:
                    consecutive_same_page = 0
           
            # Get action from Groq
            print(f"\nAnalyzing page...")
            action = get_next_action_groq(
                task,
                state['page_summary'],
                state['url'],
                step,
                action_history
            )
           
            action_history.append(action)
            print(f"Action: '{action}'")
           
            # Save step
            step_data = {
                'step': step,
                'url': state['url'],
                'screenshot': state['screenshot'],
                'action_taken': action
            }
            workflow_data['steps'].append(step_data)
           
            # Check for loops BEFORE executing
            if detect_loop(action_history, window_size=4):
                print(f"\nLOOP DETECTED - Stopping workflow")
                break
           
            # Check if stuck on same page too long
            if consecutive_same_page >= 3:
                print(f"\nSTUCK on same page for {consecutive_same_page} steps - Stopping workflow")
                break
           
            # Check completion BEFORE executing action
            action_upper = action.upper().strip()
            if action_upper == "DONE":
                print(f"\nWorkflow marked DONE by AI - completing workflow!")
                break
           
            # Execute
            result, executed_action, executed_description = execute_action(page, action)
            
            # Update step data with descriptive action
            step_data['action_description'] = executed_description
           
            # Track consecutive failures
            if result == "failed":
                consecutive_failures += 1
                print(f"Failure count: {consecutive_failures}/3")
               
                if consecutive_failures >= 3:
                    print(f"\nToo many consecutive failures - Stopping workflow")
                    break
            else:
                consecutive_failures = 0  # Reset on success
       
        time.sleep(2)
        browser.close()
   
    # Saving metadata
    with open(output_dir / "metadata.json", 'w') as f:
        json.dump(workflow_data, f, indent=2)
   
    print(f"\n{'='*60}")
    print(f"Workflow saved to: {output_dir}")
    print(f"Total steps captured: {len(workflow_data['steps'])}")
    print(f"{'='*60}\n")
    return workflow_data




# Example 
if __name__ == "__main__":
   
    workflows_to_capture = [
        {
            "url": "https://notion.so",
            "task": "Create a blank new page",
            "app_name": "Notion",
            "task_name": "new_page",
        },
    ]
   
    for workflow in workflows_to_capture:
        try:
            capture_workflow(
                url=workflow["url"],
                task=workflow["task"],
                app_name=workflow["app_name"],
                task_name=workflow["task_name"],
                max_steps=15
            )
        except KeyboardInterrupt:
            print("\n\nInterrupted by user")
            break
        except Exception as e:
            print(f"\nError: {e}")
            import traceback
            traceback.print_exc()
            continue









