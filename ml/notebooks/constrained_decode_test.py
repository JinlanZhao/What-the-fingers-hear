# ===== 约束解码（逐条，省内存）=====
# Colab 中新建 cell，运行: exec(open('constrained_decode_test.py').read())
# 或者直接粘贴本文件全部内容到新 cell
import torch, json, time

torch.cuda.empty_cache()


def constrained_generate_one(model, input_ids, attention_mask, positions,
                             max_new_tokens=512, beam_width=4):
    """单条 beam search，禁止第一步生成 ]"""
    model.eval()
    with torch.no_grad():
        _, feat = model._encode(input_ids, attention_mask, positions)
        with torch.autocast(device_type='cuda', enabled=False):
            hidden = model._initial_state(feat)
            beams = [([BOS_ID], hidden, 0.0, False)]
            for step in range(max_new_tokens):
                candidates = []
                for ids, h, lp, done in beams:
                    if done:
                        candidates.append((ids, h, lp, True))
                        continue
                    cur = torch.tensor([[ids[-1]]], dtype=torch.long, device='cuda')
                    out, new_h = model.operation_gru(model.operation_embedding(cur), h)
                    logits = model.operation_output(out[:, -1])
                    logits[:, [PAD_ID, BOS_ID]] = float('-inf')
                    if len(ids) == 2 and ids[-1] == 91:
                        logits[:, 93] = float('-inf')
                    lp_all = torch.log_softmax(logits, dim=-1)[0]
                    topk = lp_all.topk(beam_width)
                    for s, t in zip(topk.values, topk.indices):
                        candidates.append((ids + [int(t)], new_h, lp + float(s), int(t) == EOS_ID))
                candidates.sort(key=lambda x: x[2], reverse=True)
                beams = candidates[:beam_width]
                if all(b[3] for b in beams):
                    break
            best = max(beams, key=lambda x: x[2])
            return best[0]


error_samples = [ex for ex in diagnostic if ex.family != 'clean'][:5]
print('逐条约束 beam search...')
t0 = time.time()
for ex in error_samples:
    rec = TOKEN_CACHE[ex.model_input.fingerprint]
    ids = torch.tensor([rec['ids']], dtype=torch.long, device='cuda')
    att = torch.ones_like(ids)
    pos = torch.tensor([rec['position']], dtype=torch.long, device='cuda')
    seq = constrained_generate_one(model, ids, att, pos)
    body = bytes(x for x in seq if 0 <= x <= 255).decode('utf-8', errors='replace')
    is_empty = body.strip() in ('[]', '')
    try:
        ops = json.loads(body)
        vj = isinstance(ops, list)
    except Exception:
        vj = False
    print(f'  {ex.family:12s} len={len(seq):3d} empty={is_empty} valid={vj}  {body[:120]}')
    gt = ex.supervision.operation_ids
    gt_body = bytes(x for x in gt if 0 <= x <= 255).decode('utf-8', errors='replace')
    print(f'    gt len={len(gt):3d}  {gt_body[:120]}')
    del ids, att, pos
    torch.cuda.empty_cache()

print(f'耗时: {time.time() - t0:.1f}s')
