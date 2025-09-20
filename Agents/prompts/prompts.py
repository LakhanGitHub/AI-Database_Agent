import os

# Get the directory where this __init__.py file is located
module_dir = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(module_dir, 'ISS.md'), 'r', encoding='utf-8') as f:
    iss_system_prompt = f.read()
    

