import os
import re
import json
from pathlib import Path

class SDKParser:
    def __init__(self):
        # SDK is in the same backend directory
        self.sdk_path = os.path.join(os.path.dirname(__file__), 'lua-sdk')
        self.knowledge_base = {
            'functions': {},
            'modules': {},
            'examples': [],
            'documentation': {},
            'api_patterns': {}
        }
    
    def parse_sdk(self):
        """Parse all folders and files in lua-sdk"""
        print(f"Parsing SDK from: {self.sdk_path}")
        
        if not os.path.exists(self.sdk_path):
            print(f"ERROR: SDK path does not exist: {self.sdk_path}")
            return self.knowledge_base
        
        # Walk through each module folder in lua-sdk
        for module_folder in os.listdir(self.sdk_path):
            module_path = os.path.join(self.sdk_path, module_folder)
            
            if os.path.isdir(module_path):
                print(f"Parsing module: {module_folder}")
                self.parse_module(module_folder, module_path)
        
        print(f"Total functions found: {len(self.knowledge_base['functions'])}")
        print(f"Total modules found: {len(self.knowledge_base['modules'])}")
        print(f"Total examples found: {len(self.knowledge_base['examples'])}")
        
        self.analyze_patterns()
        self.save_knowledge_base()
        return self.knowledge_base
    
    def parse_module(self, module_name, module_path):
        """Parse a specific module folder"""
        self.knowledge_base['modules'][module_name] = {
            'files': [],
            'functions': [],
            'documentation': '',
            'examples': []
        }
        
        for file in os.listdir(module_path):
            file_path = os.path.join(module_path, file)
            
            if file.endswith('.lua'):
                print(f"  - Parsing Lua file: {file}")
                self.parse_lua_file(file_path, module_name)
            elif file == 'README.md' or file.lower() == 'readme.md':
                print(f"  - Parsing README: {file}")
                self.parse_readme(file_path, module_name)
    
    def parse_lua_file(self, file_path, module_name):
        """Extract functions and patterns from Lua files"""
        try:
            file_size = os.path.getsize(file_path)
            print(f"    File size: {file_size // 1024}KB")
            
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            # Skip if this looks like pure documentation
            if content.count('Parameters:') > 10 or content.count('Returns:') > 10:
                print(f"    Skipping - appears to be documentation file")
                return
            
            # Store the file
            self.knowledge_base['modules'][module_name]['files'].append({
                'path': file_path,
                'name': os.path.basename(file_path)
            })
            
            # Extract all ac. API calls
            ac_pattern = r'ac\.([a-zA-Z_]\w*)(?:\s*KATEX_INLINE_OPEN|\s*=)'
            ac_calls = re.findall(ac_pattern, content)
            
            print(f"    Found {len(set(ac_calls))} unique ac. functions")
            
            for call in set(ac_calls):
                func_name = f'ac.{call}'
                if func_name not in self.knowledge_base['functions']:
                    self.knowledge_base['functions'][func_name] = {
                        'module': module_name,
                        'usage_examples': [],
                        'occurrences': 0
                    }
                
                # Get context around the function call (smaller context for large files)
                context_size = 100 if file_size < 100000 else 50
                pattern = rf'.{{0,{context_size}}}{re.escape(func_name)}.{{0,{context_size}}}'
                contexts = re.findall(pattern, content, re.DOTALL)
                
                # Store up to 2 examples
                for context in contexts[:2]:
                    clean_context = ' '.join(context.split())  # Clean up whitespace
                    if clean_context not in self.knowledge_base['functions'][func_name]['usage_examples']:
                        self.knowledge_base['functions'][func_name]['usage_examples'].append(clean_context)
                
                self.knowledge_base['functions'][func_name]['occurrences'] += len(contexts)
            
            # Look for actual code examples (not documentation)
            code_blocks = re.findall(r'(function\s+\w+[^}]+end)', content, re.DOTALL)
            for block in code_blocks[:3]:  # Store up to 3 examples
                if len(block) < 1000 and 'Parameters:' not in block:
                    self.knowledge_base['examples'].append({
                        'module': module_name,
                        'file': os.path.basename(file_path),
                        'content': block,
                        'functions_used': list(set(ac_calls))
                    })
            
            # Extract function definitions (limit search for performance)
            if file_size < 500000:  # Only do full parsing for files under 500KB
                func_defs = re.findall(r'function\s+([a-zA-Z_][\w.:]*)\s*KATEX_INLINE_OPEN([^)]*)KATEX_INLINE_CLOSE', content[:50000])  # Check first 50k chars
                for func_name, params in func_defs:
                    if func_name not in self.knowledge_base['functions']:
                        self.knowledge_base['functions'][func_name] = {
                            'module': module_name,
                            'parameters': [p.strip() for p in params.split(',') if p.strip()],
                            'type': 'definition',
                            'file': os.path.basename(file_path)
                        }
                    self.knowledge_base['modules'][module_name]['functions'].append(func_name)
            
            print(f"    ✓ Parsed successfully")
            
        except Exception as e:
            print(f"    ERROR parsing {file_path}: {str(e)}")
            import traceback
            traceback.print_exc()
    
    def parse_readme(self, file_path, module_name):
        """Parse README.md for documentation and examples"""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            # Store documentation (first 5000 chars only to keep size manageable)
            self.knowledge_base['modules'][module_name]['documentation'] = content[:5000]
            
            # Extract code blocks from markdown
            code_blocks = re.findall(r'```lua?\n(.*?)\n```', content, re.DOTALL)
            print(f"    Found {len(code_blocks)} code examples in README")
            
            for i, block in enumerate(code_blocks[:5]):  # Store up to 5 examples
                # Skip documentation-like blocks
                if 'Parameters:' not in block and 'Returns:' not in block:
                    self.knowledge_base['examples'].append({
                        'module': module_name,
                        'source': 'README',
                        'content': block.strip()[:1000],  # Limit size
                        'index': i
                    })
            
            # Extract function descriptions (common patterns in docs)
            # Pattern: `function_name` - description
            func_docs = re.findall(r'`(ac\.\w+)`\s*[-:]?\s*([^\n]+)', content)
            for func, desc in func_docs:
                if func in self.knowledge_base['functions']:
                    self.knowledge_base['functions'][func]['description'] = desc.strip()
            
        except Exception as e:
            print(f"    ERROR parsing README: {str(e)}")
    
    def analyze_patterns(self):
        """Analyze common patterns across all examples"""
        patterns = {
            'update_loop': [],
            'event_handlers': [],
            'conditionals': []
        }
        
        for example in self.knowledge_base['examples']:
            content = example.get('content', '')
            
            # Find update loops
            if 'function script.update' in content or 'function update' in content:
                patterns['update_loop'].append({
                    'module': example.get('module', 'unknown'),
                    'preview': content[:200]
                })
            
            # Find event patterns
            if 'onEvent' in content or 'event' in content.lower():
                patterns['event_handlers'].append({
                    'module': example.get('module', 'unknown'),
                    'preview': content[:200]
                })
            
            # Find conditional patterns
            if_patterns = re.findall(r'if\s+([^then]+)\s+then', content)
            for pattern in if_patterns[:3]:  # Limit to 3 per example
                patterns['conditionals'].append({
                    'condition': pattern.strip(),
                    'module': example.get('module', 'unknown')
                })
        
        self.knowledge_base['api_patterns'] = patterns
    
    def save_knowledge_base(self):
        """Save parsed knowledge to JSON"""
        output_path = os.path.join(os.path.dirname(__file__), 'knowledge_base.json')
        
        try:
            # Ensure we have data before saving
            if not self.knowledge_base['functions'] and not self.knowledge_base['modules']:
                print("WARNING: No data to save!")
                return
            
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(self.knowledge_base, f, indent=2, ensure_ascii=False)
            
            file_size = os.path.getsize(output_path)
            print(f"\n✓ Knowledge base saved to {output_path}")
            print(f"  File size: {file_size // 1024}KB")
            
            # Print summary
            print("\n=== SDK Parsing Summary ===")
            print(f"Modules found: {len(self.knowledge_base['modules'])}")
            print(f"Functions found: {len(self.knowledge_base['functions'])}")
            print(f"Examples found: {len(self.knowledge_base['examples'])}")
            print(f"Modules: {', '.join(self.knowledge_base['modules'].keys())}")
            
        except Exception as e:
            print(f"ERROR saving knowledge base: {str(e)}")
            import traceback
            traceback.print_exc()