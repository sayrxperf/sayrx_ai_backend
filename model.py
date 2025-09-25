import torch
import torch.nn as nn
import json
import re

class ACLuaGenerator:
    def __init__(self):
        self.templates = self.load_templates()
        self.patterns = self.load_patterns()
        
    def load_templates(self):
        # Load your AC Lua script templates
        return {
            "blinker_sound": """
local turnSignals = ac.getCarState(1).turnSignals

function script.update(dt)
    if turnSignals > 0 then
        ac.playSound("blinker.wav", 0.5)
    end
end
""",
            "speed_limiter": """
function script.update(dt)
    local speed = ac.getCarState(1).speedKmh
    if speed > {limit} then
        ac.setThrottle(0)
    end
end
""",
            # Add more templates
        }
    
    def load_patterns(self):
        return {
            r"blinker|turn signal|indicator": "blinker_sound",
            r"speed limit|limiter": "speed_limiter",
            # Add more patterns
        }
    
    def generate(self, prompt):
        prompt_lower = prompt.lower()
        
        # Pattern matching approach (simple to start)
        for pattern, template_key in self.patterns.items():
            if re.search(pattern, prompt_lower):
                template = self.templates.get(template_key, "")
                
                # Extract parameters from prompt
                params = self.extract_parameters(prompt)
                
                # Fill template with parameters
                for key, value in params.items():
                    template = template.replace(f"{{{key}}}", str(value))
                
                return template
        
        return "-- Could not generate script for this request"
    
    def extract_parameters(self, prompt):
        params = {}
        
        # Extract numbers for limits
        numbers = re.findall(r'\d+', prompt)
        if numbers:
            params['limit'] = numbers[0]
            
        return params