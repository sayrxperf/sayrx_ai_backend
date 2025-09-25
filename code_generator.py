import json
import re
from typing import Dict, List
import os

class ACCodeGenerator:
    def __init__(self):
        kb_path = os.path.join(os.path.dirname(__file__), 'knowledge_base.json')
        if os.path.exists(kb_path):
            with open(kb_path, 'r', encoding='utf-8') as f:
                self.knowledge = json.load(f)
        else:
            self.knowledge = {'functions': {}, 'examples': [], 'modules': {}}
        
        # First load hardcoded patterns
        self.code_patterns = self.extract_code_patterns()
        
        # Define available options
        self.script_options = self.define_script_options()
        
        # Define combinable elements
        self.combinable_elements = self.define_combinable_elements()
    
    def define_combinable_elements(self):
        """Define elements that can be combined"""
        return {
            'car_display': {
                'speed': {
                    'name': 'Speed',
                    'code': """    -- Speed display
    local speed = car.speedKmh or 0
    display.text{{
        text = string.format("%.0f km/h", speed),
        pos = vec2(64, {y}),
        letter = vec2(18, 22),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'gear': {
                    'name': 'Gear',
                    'code': """    -- Gear display
    local gear = car.gear or 0
    display.text{{
        text = "Gear: " .. tostring(gear),
        pos = vec2(64, {y}),
        letter = vec2(18, 22),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'rpm': {
                    'name': 'RPM',
                    'code': """    -- RPM display
    local rpm = car.rpm or 0
    display.text{{
        text = string.format("%.0f RPM", rpm),
        pos = vec2(64, {y}),
        letter = vec2(16, 20),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'turbo': {
                    'name': 'Turbo Boost',
                    'code': """    -- Turbo display
    local boost = car.turboBoost or 0
    display.text{{
        text = string.format("Boost: %.2f bar", boost),
        pos = vec2(64, {y}),
        letter = vec2(16, 20),
        color = rgbm(0, 0.8, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'fuel': {
                    'name': 'Fuel Level',
                    'code': """    -- Fuel display
    local fuel = car.fuel or 0
    display.text{{
        text = string.format("Fuel: %.1f L", fuel),
        pos = vec2(64, {y}),
        letter = vec2(16, 20),
        color = fuel < 10 and rgbm(1, 0.5, 0, 1) or rgbm(1, 1, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'lap_time': {
                    'name': 'Current Lap Time',
                    'code': """    -- Lap time display
    local lapTime = car.lapTimeMs or 0
    display.text{{
        text = string.format("Lap: %d:%06.3f", math.floor(lapTime / 60000), (lapTime % 60000) / 1000),
        pos = vec2(64, {y}),
        letter = vec2(14, 18),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'best_lap': {
                    'name': 'Best Lap Time',
                    'code': """    -- Best lap display
    local bestLap = car.bestLapTimeMs or 0
    display.text{{
        text = string.format("Best: %d:%06.3f", math.floor(bestLap / 60000), (bestLap % 60000) / 1000),
        pos = vec2(64, {y}),
        letter = vec2(14, 18),
        color = rgbm(0, 1, 0, 1),
        font = 'default'
    }}""",
                    'height': 25
                },
                'water_temp': {
                    'name': 'Water Temperature',
                    'code': """    -- Water temperature
    local temp = car.waterTemperature or 0
    display.text{{
        text = string.format("Water: %.0f°C", temp),
        pos = vec2(64, {y}),
        letter = vec2(16, 20),
        color = temp > 105 and rgbm(1, 0, 0, 1) or rgbm(1, 1, 1, 1),
        font = 'default'
    }}""",
                    'height': 25
                }
            }
        }
    
    def define_script_options(self):
        """Define all available script options - ONLY CAR DISPLAY"""
        options = {
            'car_display': {
                'name': 'Car Display Scripts',
                'description': 'Display data on scriptable displays',
                'options': [
                    {
                        'id': 'custom_combination',
                        'name': '🔧 Custom Combination',
                        'description': 'Combine multiple display elements',
                        'preview': 'Mix and match any display elements',
                        'special': 'combine'
                    },
                    {
                        'id': 'speed_display',
                        'name': 'Speed Display',
                        'description': 'Show current speed in km/h',
                        'preview': 'Shows: 120 km/h'
                    },
                    {
                        'id': 'gear_display',
                        'name': 'Gear Indicator',
                        'description': 'Show current gear',
                        'preview': 'Shows: Gear: 3'
                    },
                    {
                        'id': 'rpm_display',
                        'name': 'RPM Display',
                        'description': 'Show engine RPM',
                        'preview': 'Shows: 6500 RPM'
                    },
                    {
                        'id': 'lap_time_display',
                        'name': 'Lap Times',
                        'description': 'Show current and best lap times',
                        'preview': 'Shows: LAP: 1:23.456 / BEST: 1:22.123'
                    },
                    {
                        'id': 'turbo_display',
                        'name': 'Turbo Boost Display',
                        'description': 'Show turbo pressure',
                        'preview': 'Shows: Boost: 1.5 bar'
                    },
                    {
                        'id': 'multi_info',
                        'name': 'Multi-Info Display',
                        'description': 'Speed, Gear, RPM all in one',
                        'preview': 'Shows: Multiple values'
                    },
                    {
                        'id': 'fuel_display',
                        'name': 'Fuel Level',
                        'description': 'Show remaining fuel',
                        'preview': 'Shows: 45.5 L'
                    },
                    {
                        'id': 'temperature_display',
                        'name': 'Water Temperature',
                        'description': 'Show engine water temperature',
                        'preview': 'Shows: 92°C'
                    },
                    {
                        'id': 'shift_light',
                        'name': 'Shift Light Indicator',
                        'description': 'Flashing shift indicator',
                        'preview': 'Flashes at optimal shift point'
                    },
                    {
                        'id': 'black_background',
                        'name': 'Black Background',
                        'description': 'Fill display with black',
                        'preview': 'Solid black background'
                    }
                ]
            }
        }
        
        return options
    
    def generate_combination(self, category_id, selected_elements):
        """Generate combined script from selected elements"""
        if category_id not in self.combinable_elements:
            return self.get_default_display_code()
        
        elements = self.combinable_elements[category_id]
        code_parts = []
        
        # Start with function header
        code_parts.append("function script.update(dt)")
        
        # Calculate positions
        y_position = 10
        
        # Add each selected element
        for elem_id in selected_elements:
            if elem_id in elements:
                element = elements[elem_id]
                # Replace {y} placeholder with actual position
                element_code = element['code'].replace('{y}', str(y_position))
                code_parts.append(element_code)
                y_position += element.get('height', 25) + 5  # 5px spacing
        
        # Close function
        code_parts.append("end")
        
        return '\n'.join(code_parts)
    
    def get_combinable_elements_for_category(self, category_id):
        """Get list of elements that can be combined for a category"""
        if category_id not in self.combinable_elements:
            return []
        
        elements = self.combinable_elements[category_id]
        return [
            {
                'id': elem_id,
                'name': elem_data['name'],
                'category': category_id
            }
            for elem_id, elem_data in elements.items()
        ]
    
    def get_all_categories(self):
        """Get all available script categories"""
        return [
            {
                'id': key,
                'name': value['name'],
                'description': value['description'],
                'count': len(value['options'])
            }
            for key, value in self.script_options.items()
        ]
    
    def get_category_options(self, category_id):
        """Get all options for a specific category"""
        if category_id in self.script_options:
            return self.script_options[category_id]['options']
        return []
    
    def generate_from_option(self, category_id, option_id):
        """Generate code for a specific option"""
        # Special handling for combinations
        if option_id in ['custom_combination']:
            return None  # Will be handled by generate_combination
        
        # Map option IDs to actual code
        pattern_id = option_id
        if pattern_id in self.code_patterns:
            return self.code_patterns[pattern_id]
        
        # Generate based on option ID
        return self.generate_dynamic_code(category_id, option_id)
    
    def generate_dynamic_code(self, category_id, option_id):
        """Dynamically generate code for options"""
        if option_id == 'multi_info':
            return """function script.update(dt)
    -- Multi-info display
    local speed = car.speedKmh or 0
    local gear = car.gear or 0
    local rpm = car.rpm or 0
    
    display.text{
        text = string.format("%.0f km/h", speed),
        pos = vec2(64, 30),
        letter = vec2(18, 22),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }
    
    display.text{
        text = "Gear: " .. tostring(gear),
        pos = vec2(64, 60),
        letter = vec2(18, 22),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }
    
    display.text{
        text = string.format("%.0f RPM", rpm),
        pos = vec2(64, 90),
        letter = vec2(16, 20),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }
end"""
        else:
            return self.get_default_display_code()
    
    def extract_code_patterns(self):
        """Extract actual code patterns"""
        patterns = {
            'speed_display': """function script.update(dt)
    local speed = car.speedKmh or 0
    
    display.text{
        text = string.format("%.0f km/h", speed),
        pos = vec2(64, 64),
        letter = vec2(30, 45),
        color = rgbm(1, 1, 1, 1),
        font = 'default',
        alignment = 1.5
    }
end""",
            'gear_display': """function script.update(dt)
    local gear = car.gear or 0
    
    display.text{
        text = "Gear: " .. tostring(gear),
        pos = vec2(64, 64),
        letter = vec2(24, 32),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }
end""",
            'rpm_display': """function script.update(dt)
    local rpm = car.rpm or 0
    
    display.text{
        text = string.format("%.0f RPM", rpm),
        pos = vec2(64, 64),
        letter = vec2(20, 28),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }
end""",
            'fuel_display': """function script.update(dt)
    local fuel = car.fuel or 0
    
    display.text{
        text = string.format("Fuel: %.1f L", fuel),
        pos = vec2(64, 64),
        letter = vec2(18, 24),
        color = fuel < 10 and rgbm(1, 0.5, 0, 1) or rgbm(1, 1, 1, 1),
        font = 'default'
    }
end""",
            'temperature_display': """function script.update(dt)
    local temp = car.waterTemperature or 0
    
    display.text{
        text = string.format("Water: %.0f°C", temp),
        pos = vec2(64, 64),
        letter = vec2(18, 24),
        color = temp > 105 and rgbm(1, 0, 0, 1) or rgbm(1, 1, 1, 1),
        font = 'default'
    }
end""",
            'turbo_display': """function script.update(dt)
    local boost = car.turboBoost or 0
    
    display.text{
        text = string.format("Boost: %.2f bar", boost),
        pos = vec2(64, 64),
        letter = vec2(18, 24),
        color = rgbm(0, 0.8, 1, 1),
        font = 'default'
    }
end""",
            'lap_time_display': """function script.update(dt)
    local lapTime = car.lapTimeMs or 0
    local bestLap = car.bestLapTimeMs or 0
    
    display.text{
        text = string.format("Lap: %d:%06.3f", math.floor(lapTime / 60000), (lapTime % 60000) / 1000),
        pos = vec2(64, 50),
        letter = vec2(14, 18),
        color = rgbm(1, 1, 1, 1),
        font = 'default'
    }
    
    display.text{
        text = string.format("Best: %d:%06.3f", math.floor(bestLap / 60000), (bestLap % 60000) / 1000),
        pos = vec2(64, 78),
        letter = vec2(14, 18),
        color = rgbm(0, 1, 0, 1),
        font = 'default'
    }
end""",
            'shift_light': """function script.update(dt)
    local rpm = car.rpm or 0
    local maxRpm = car.rpmLimiter or 8000
    local shiftPoint = maxRpm * 0.95
    
    if rpm > shiftPoint then
        -- Flash red background
        local flash = math.floor(os.clock() * 10) % 2 == 0
        if flash then
            ui.drawRectFilled(vec2(0, 0), vec2(128, 128), rgbm(1, 0, 0, 1))
        end
        
        display.text{
            text = "SHIFT!",
            pos = vec2(64, 64),
            letter = vec2(30, 40),
            color = rgbm(1, 1, 1, 1),
            font = 'default'
        }
    end
end""",
            'black_background': """function script.update(dt)
    -- Fill display with black
    ui.drawRectFilled(vec2(0, 0), vec2(128, 128), rgbm(0, 0, 0, 1))
end"""
        }
        return patterns
    
    def get_default_display_code(self):
        """Return a default display code template"""
        return """function script.update(dt)
    display.text{
        text = "Configure Display",
        pos = vec2(64, 64),
        letter = vec2(20, 30),
        color = rgbm(1, 1, 1, 1),
        font = 'default',
        alignment = 1.5
    }
end"""

    # Add these methods that were referenced but missing
    def understand_request(self, prompt):
        """Understand what the user is asking for"""
        prompt_lower = prompt.lower()
        
        if 'speed' in prompt_lower:
            return 'speed_display'
        elif 'gear' in prompt_lower:
            return 'gear_display'
        elif 'rpm' in prompt_lower:
            return 'rpm_display'
        else:
            return 'general_display'
    
    def generate_code(self, prompt):
        """Generate code based on a text prompt"""
        intent = self.understand_request(prompt)
        
        if intent in self.code_patterns:
            return self.code_patterns[intent]
        else:
            return self.get_default_display_code()