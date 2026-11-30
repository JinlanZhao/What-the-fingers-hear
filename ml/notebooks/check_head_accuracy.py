# ===== Classification Head Accuracy Check =====
# Check how accurately the 9 heads predict on the diagnostic set, to decide whether heads-to-operations is worthwhile
import torch
from collections import Counter

torch.cuda.empty_cache()
model.eval()

head_names = list(HEADS)
correct = Counter()
total = Counter()
field_details = {h: {'correct': 0, 'wrong': 0, 'examples': []} for h in head_names}

error_examples = [ex for ex in diagnostic if ex.family != 'clean']

with torch.no_grad():
    for ex in error_examples:
        rec = TOKEN_CACHE[ex.model_input.fingerprint]
        ids = torch.tensor([rec['ids']], dtype=torch.long, device='cuda')
        att = torch.ones_like(ids)
        pos = torch.tensor([rec['position']], dtype=torch.long, device='cuda')
        # dummy operation input for forward pass
        op_in = torch.full((1, 1), PAD_ID, dtype=torch.long, device='cuda')

        with torch.autocast(device_type='cuda', dtype=AMP_DTYPE):
            outputs = model(ids, att, pos, op_in)

        targets = ex.supervision.head_targets
        for j, h in enumerate(head_names):
            pred = int(outputs[h][0].argmax(-1).cpu())
            gold = targets[j]
            total[h] += 1
            if pred == gold:
                correct[h] += 1
                field_details[h]['correct'] += 1
            else:
                field_details[h]['wrong'] += 1
                pred_label = LABELS[h][pred] if pred < len(LABELS[h]) else f'OOV:{pred}'
                gold_label = LABELS[h][gold] if gold < len(LABELS[h]) else f'OOV:{gold}'
                if len(field_details[h]['examples']) < 3:
                    field_details[h]['examples'].append(
                        f'{ex.family}: pred={pred_label} gold={gold_label}')

        del ids, att, pos, op_in, outputs

print(f'Diagnostic set error samples: {len(error_examples)} items')
print(f'{"field":12s} {"correct":>7s} {"total":>7s} {"accuracy":>8s}')
print('-' * 40)
overall_correct = 0
overall_total = 0
for h in head_names:
    acc = correct[h] / total[h] if total[h] else 0
    overall_correct += correct[h]
    overall_total += total[h]
    print(f'{h:12s} {correct[h]:7d} {total[h]:7d} {acc:8.1%}')
    for eg in field_details[h]['examples']:
        print(f'  e.g. {eg}')

print('-' * 40)
print(f'{"overall":12s} {overall_correct:7d} {overall_total:7d} {overall_correct/overall_total:8.1%}')
print()

# Group by family
print('Grouped by error type:')
family_correct = Counter()
family_total = Counter()
for ex in error_examples:
    rec = TOKEN_CACHE[ex.model_input.fingerprint]
    ids = torch.tensor([rec['ids']], dtype=torch.long, device='cuda')
    att = torch.ones_like(ids)
    pos = torch.tensor([rec['position']], dtype=torch.long, device='cuda')
    op_in = torch.full((1, 1), PAD_ID, dtype=torch.long, device='cuda')
    with torch.no_grad(), torch.autocast(device_type='cuda', dtype=AMP_DTYPE):
        outputs = model(ids, att, pos, op_in)
    targets = ex.supervision.head_targets
    all_correct = True
    for j, h in enumerate(head_names):
        pred = int(outputs[h][0].argmax(-1).cpu())
        if pred == targets[j]:
            family_correct[ex.family] += 1
        else:
            all_correct = False
        family_total[ex.family] += 1
    if all_correct:
        family_correct[ex.family + '_all9'] += 1
    family_total[ex.family + '_all9'] += 1
    del ids, att, pos, op_in, outputs

print(f'{"family":20s} {"per-field acc":>14s} {"all-9-correct":>14s}')
for fam in sorted(set(ex.family for ex in error_examples)):
    fa = family_correct[fam] / family_total[fam] if family_total[fam] else 0
    aa = family_correct[fam + '_all9'] / family_total[fam + '_all9'] if family_total[fam + '_all9'] else 0
    print(f'{fam:20s} {fa:14.1%} {aa:14.1%}')

torch.cuda.empty_cache()
