import glob, os, shutil
import torch
from ultralytics import YOLO

assert torch.cuda.is_available(), "GPU kapalı: Settings > Accelerator > GPU T4 x2 seçin."

bulunan = glob.glob("/kaggle/input/**/last.pt", recursive=True)
assert len(bulunan) == 1, f"Veri seti eklenmemiş ya da birden fazla: {bulunan}"
paket = os.path.dirname(bulunan[0])

# /kaggle/input salt okunur; görüntüler çıktıya karışmasın diye /kaggle/tmp'ye kopyalanır.
shutil.copytree(f"{paket}/veri_seti", "/kaggle/tmp/veri_seti", dirs_exist_ok=True)
with open("/kaggle/tmp/data.yaml", "w") as f:
    f.write("path: /kaggle/tmp/veri_seti\ntrain: images/train\nval: images/val\nnc: 1\nnames:\n  0: Cukur\n")

# Önceki en iyi model de taşınır: sonraki turlar onu geçemezse best.pt yine elde kalır.
cikti = "/kaggle/working/cukur"
if not os.path.exists(f"{cikti}/weights/last.pt"):
    os.makedirs(f"{cikti}/weights", exist_ok=True)
    for ad, yeri in (("last.pt", "weights"), ("best.pt", "weights"), ("results.csv", ".")):
        shutil.copy(f"{paket}/{ad}", f"{cikti}/{yeri}/{ad}")

def durumu_uyumla(trainer):
    # Mac'te (MPS) kaydedilen optimizer durumu CUDA'nın "fused" çekirdeğiyle uyuşmuyor.
    opt = trainer.optimizer
    for grup in opt.param_groups:
        grup["fused"], grup["foreach"] = False, False
        for p in grup["params"]:
            durum = opt.state.get(p, {})
            for ad in ("exp_avg", "exp_avg_sq"):
                if ad in durum:
                    durum[ad] = durum[ad].to(device=p.device, dtype=p.dtype).contiguous()
            if "step" in durum:
                durum["step"] = durum["step"].cpu()

model = YOLO(f"{cikti}/weights/last.pt")
model.add_callback("on_train_start", durumu_uyumla)
model.train(
    resume=True, data="/kaggle/tmp/data.yaml", save_dir=cikti, device=0, workers=4, channels_last=False
)
