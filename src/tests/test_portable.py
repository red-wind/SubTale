"""Exercise the unpacked application without registration or public downloads."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zipfile

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC/'app'))
import modelhub as hub


class Portable(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/'第一份'
        self.root.mkdir()
        self.hw = hub.hardware('')
        self.cfg = hub.settings(self.root/'data')
        self.model = hub.catalog()['hy18']
        self.f = self.model['files'][0]

    def runtime(self):
        self.assertIsNotNone(importlib.util.find_spec('portable'), 'No in-place preparation worker')
        import portable
        return portable

    def test_fresh_folder_and_shared_library(self):
        dest = hub.location(self.root, self.model, self.f, self.cfg)
        self.assertEqual(dest, self.root/'models/translation'/self.f['name'])
        shared = self.root.parent/'共享目录'
        self.cfg['model_root'] = str(shared)
        self.assertEqual(hub.location(self.root, self.model, self.f, self.cfg),
                         shared/'translation'/self.f['name'])
        with self.assertRaises(ValueError):
            hub.location(self.root, self.model, self.f, dict(self.cfg,model_root='../shared'))

    def test_only_needed_components(self):
        p = self.runtime()
        self.assertEqual(p.requirements(self.cfg, self.hw, False, True), ({'cpu'},['hy18']))
        self.assertEqual(p.requirements(self.cfg, self.hw, True, False), ({'lib','vad'},['base']))
        self.assertEqual(p.requirements(self.cfg, self.hw, False, False), (set(),[]))
        gpu = hub.hardware('RTX 4070, 8.9, 12288')
        self.assertEqual(p.requirements(self.cfg,gpu,True,True)[0],{'lib','vad','cpu','vulkan','nvidia'})
        self.assertEqual(p.requirements(dict(self.cfg,device='cpu'),gpu,True,True)[0],{'lib','vad','cpu'})

    def test_combined_job_computes_correct_estimate_for_both_speech_and_text(self):
        p=self.runtime()
        gpu=hub.hardware('RTX 4070, 8.9, 12288')
        result=p.inspect(self.root,self.cfg,gpu,True,True)
        self.assertFalse(result['ready'])
        self.assertIn('nvidia',result['groups'])
        self.assertIn('vulkan',result['groups'])
        self.assertGreater(result['needed'],8000000000)

    def test_verified_cache_is_reused_after_move_and_repairs_missing_runtime(self):
        p=self.runtime()
        cache=self.root/'cache'
        cache.mkdir()
        bundle=cache/'sample.zip'
        with zipfile.ZipFile(bundle,'w') as z:
            z.writestr('engine.bin',b'local')
        rec=dict(name=bundle.name,group='cpu',sha256=hashlib.sha256(bundle.read_bytes()).hexdigest(),
                 size=bundle.stat().st_size,url='https://example.invalid/unused')
        with patch.object(p,'ASSETS',[rec]):
            self.assertGreater(p.pending(self.root,{'cpu'})[0]['size'],0)
            p.prepare_components(self.root,{'cpu'},online=False)
            self.assertEqual((self.root/'runtime/cpu/engine.bin').read_bytes(),b'local')
            moved=self.root.rename(self.root.parent/'移动后')
            self.assertEqual(p.pending(moved,{'cpu'}),[])
            (moved/'runtime/cpu/engine.bin').unlink()
            self.assertEqual(p.pending(moved,{'cpu'}),[rec])
            p.prepare_components(moved,{'cpu'},online=False)
            self.assertEqual((moved/'runtime/cpu/engine.bin').read_bytes(),b'local')
            (moved/'runtime/cpu/engine.bin').unlink()
            (moved/'cache/sample.zip').write_bytes(b'not an archive')
            with self.assertRaises(ValueError):
                p.prepare_components(moved,{'cpu'},online=False)
            self.assertEqual(p.pending(moved,{'cpu'}),[rec])

    def test_dropped_models_and_explicit_links_survive_move(self):
        f={'name':'test.gguf','size':4,'sha256':hashlib.sha256(b'GGUF').hexdigest()}
        tiny=dict(self.model,files=[f])
        with patch.dict(hub.catalog(),hy18=tiny):
            model=self.root/'models/custom/nested/another-name.gguf'
            model.parent.mkdir(parents=True)
            model.write_bytes(b'GGUF')
            self.assertTrue(hub.ready(self.root,tiny,self.cfg))
            self.assertEqual(hub.location(self.root,tiny,f,self.cfg),model)
            self.cfg['external']['hy18']=str(model)
            hub.save_preferences(self.root,self.root/'data',self.cfg)
            moved=self.root.rename(self.root.parent/'第二份')
            prefs=hub.settings(moved/'data')
            self.assertEqual(hub.location(moved,tiny,f,prefs),moved/'models/custom/nested/another-name.gguf')

    def test_shared_storage_never_replaces_existing_weights(self):
        folder=self.root/'other-app'
        dest=folder/'translation'/self.f['name']
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b'my version')
        self.cfg['model_root']=str(folder)
        with self.assertRaisesRegex(ValueError,'(?i)existing|同名'):
            hub.ensure(self.root,'hy18',self.cfg,online=False)
        self.assertEqual(dest.read_bytes(),b'my version')

    def test_no_download_for_a_missing_unused_speech_model(self):
        p=self.runtime()
        model=self.root/'models/translation/sample.gguf'
        model.parent.mkdir(parents=True)
        model.write_bytes(b'GGUF')
        tiny=dict(self.model,files=[dict(name=model.name,size=4,sha256=hashlib.sha256(b'GGUF').hexdigest())])
        with patch.dict(hub.catalog(),hy18=tiny),patch.object(p,'ASSETS',[]):
            cfg=dict(self.cfg,speech='large-v2',translation='hy18')
            info=p.inspect(self.root,cfg,self.hw,False,True)
            self.assertEqual(info['needed'],0)
            p.prepare(self.root,cfg,self.hw,info,lambda *a:None)
            self.assertTrue(p.inspect(self.root,cfg,self.hw,False,True)['ready'])
            self.assertFalse((self.root/'models/whisper').exists())

    def test_plan_counts_only_remaining_download(self):
        p=self.runtime()
        target=hub.location(self.root,self.model,self.f,self.cfg)
        target.parent.mkdir(parents=True)
        target.with_suffix(target.suffix+'.part').write_bytes(b'partial')
        with patch.object(p,'ASSETS',[]):
            result=p.inspect(self.root,self.cfg,self.hw,False,True)
            self.assertEqual(result['needed'],self.f['size']-7)

    def test_package_launches_without_setup_scripts(self):
        package=SRC.parent/'dist/SubTale-win-x64.zip'
        self.assertTrue(package.exists())
        with zipfile.ZipFile(package) as z:
            contents=set(z.namelist())
            self.assertFalse(any(name.lower().endswith(('.cmd','.bat','.subkit')) for name in contents))
            for folder in ['models/whisper','models/translation','data','runtime','cache','logs']:
                self.assertIn('SubTale/'+folder+'/',contents)
            self.assertIn('SubTale/app/portable.py',contents)
