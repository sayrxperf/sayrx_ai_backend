import torch
from transformers import GPT2LMHeadModel, GPT2Tokenizer, TextDataset, DataCollatorForLanguageModeling
from transformers import Trainer, TrainingArguments

class ACLuaTrainer:
    def __init__(self):
        self.tokenizer = GPT2Tokenizer.from_pretrained('gpt2')
        self.model = GPT2LMHeadModel.from_pretrained('gpt2')
        
    def prepare_dataset(self, data_path):
        # Load your collected AC Lua scripts
        with open(data_path, 'r') as f:
            scripts = f.read()
        
        # Tokenize
        self.tokenizer.pad_token = self.tokenizer.eos_token
        
        dataset = TextDataset(
            tokenizer=self.tokenizer,
            file_path=data_path,
            block_size=128
        )
        
        return dataset
    
    def train(self, dataset):
        training_args = TrainingArguments(
            output_dir='./ac-lua-model',
            overwrite_output_dir=True,
            num_train_epochs=3,
            per_device_train_batch_size=4,
            save_steps=500,
            save_total_limit=2,
        )
        
        data_collator = DataCollatorForLanguageModeling(
            tokenizer=self.tokenizer,
            mlm=False,
        )
        
        trainer = Trainer(
            model=self.model,
            args=training_args,
            data_collator=data_collator,
            train_dataset=dataset,
        )
        
        trainer.train()
        trainer.save_model('./ac-lua-model')