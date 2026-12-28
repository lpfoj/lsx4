"""One bounded admission-reason diagnostic, no FPS claim or renderer override."""
import hashlib,json,subprocess,sys,time
from pathlib import Path
import sons_primary_parity_control as p
import capture_ps5_presenter_counters as counters
ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-live-profiles-20261031')
def main(label,measure_first=False,deep_first=False):
    assert label.isalnum();owner,_=p.owned()
    tag=Path(owner['nativeUpdate']['source']).name.split('-')[2].upper()
    newer_tag=tag in ('R132','R133','R134','R135','R136','R137','R138','R139','R140','R141','R142','R143')
    assert tag in ('R94','R95','R96','R97','R100','R102','R103','R104','R105','R106','R107','R108','R109','R110','R111','R112','R113','R114','R115','R116','R117','R118','R119','R120','R121','R122','R123','R124','R125','R126','R127','R128','R129','R130','R131') or newer_tag
    assert owner['stageAccountingTrial']['status']=='parked'
    ROOT.mkdir(parents=True,exist_ok=True)
    out=ROOT/('tile-admission-'+label);out.mkdir(exist_ok=False)
    counters.LAYOUT=counters.LAYOUT.with_name('presenter-layout-'+tag)
    counters.ROOT=ROOT
    receipt=dict(owner=owner,diagnosticOnly=True,fpsClaim=False,decisionChanged=False)
    guard_ms=180000 if measure_first else 180000 if deep_first else 60000
    receipt['guardMilliseconds']=guard_ms
    guard=subprocess.Popen([*p.D.base,'shell','input','swipe','185','205','185','205',str(guard_ms)],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        if owner['beginWatchTrial']['status']=='parked':
            p.begin_input_watch()
        else:
            assert owner['beginWatchTrial']['status']=='active'
        time.sleep(3)
        (out/'before.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        if measure_first:
            original=Path(r'D:/LProj/PetProj/tlou-gold-vivo-20261006/measure_tlou_window.py')
            receipt['fpsHarnessSha256']=hashlib.sha256(original.read_bytes()).hexdigest()
            with (out/'measurement.txt').open('xb') as output:
                subprocess.run([sys.executable,str(original),'--out',str(out/'window'),
                    '--seconds','20','--target','10AG263F1B001HM'],stdout=output,
                    stderr=subprocess.STDOUT,timeout=90).check_returncode()
            (out/'after-fps.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
            metrics=json.loads((out/'window'/'frame-metrics.json').read_text())
            assert metrics['layer']['kind']=='game-blast-surfaceview' and metrics['layer']['totalFrames']>0
            receipt['fpsClaim']='Pending full visual review and clocks, original harness unmodified'
            print('Original20s window saved, separate diagnosis begins',flush=True)
        if measure_first or deep_first:
            import capture_ps5_deep_parity as deep
            deep.reference.ROOT=ROOT
            deep.capture('own',label,999)
        selection={'graphics_pipeline_bundle_stats.selected_draws','tile_batch_groups','tile_batch_draws'}
        selection|={'resident_attachment_forks','resident_attachment_handoffs'}
        selection|={'readonly_allocation_'+n for n in ('requests','hits','returns','destroys')}
        selection|={'tile_admission_audit.'+n for n in ('total','admitted','no_resident','no_batch','no_execute',
            'no_color_owner','no_depth_owner','non_native','raster_capture','validation','retirement','key','mismatch')}
        if tag=='R107':selection|={'program_uploads.stats.uploads','program_uploads.stats.allocations'}
        if tag in ('R114','R115','R116','R117','R118','R119','R120','R121','R122','R123','R124','R125','R126'):selection|={'program_uploads.stats.'+n for n in ('uploads','bytes','allocations','rewinds','refusals')}
        if tag=='R108':selection|={'queued_completion_polls','queued_completion_reaps'}
        if tag in ('R109','R110','R111','R112','R113','R114','R115','R116','R117','R118','R119','R120','R121','R122','R123','R124','R125','R126','R127','R128','R129','R130','R131') or newer_tag:
            selection={k for k in selection if not k.startswith('readonly_allocation_')}
            if tag not in ('R114','R115','R116','R117','R118','R119','R120','R121','R122','R123','R124','R125','R126','R127','R128','R129','R130','R131') and not newer_tag:
                selection|={'device_samplers.stats.'+n for n in ('requests','hits','creates','bypasses','failures')}
        if tag in ('R127','R128','R129','R130','R131') or newer_tag:selection|={'graphics_descriptor_arena.stats.'+n for n in ('requests','allocations','creates','resets','refusals')}
        if tag in ('R138','R139','R140','R141','R142','R143'):


            selection={k for k in selection if not k.startswith('graphics_descriptor_arena.stats.')}
            selection|={'retired_graphics_commands.stats.'+n for n in ('checkouts','hits')}
            selection|={'retired_secondary_commands.stats.'+n for n in ('requests','hits')}
            if tag in ('R139','R140','R141','R142','R143'):
                selection|={'retired_tile_wrappers.stats.'+n for n in ('requests','hits')}
        assert len(selection)<=24, 'Keep the original bounded inline-field diagnostic limit'
        first=counters.read(label+'FrameStart',selection,True)
        p.begin_stage_accounting();time.sleep(13)
        snapshot=counters.read(label+'Admission',selection,True)
        if tag in ('R140','R141','R142','R143'):
            import inspect_own_ps5_stages as stages
            stages.main(label+'StageCosts',ROOT)
        selected={k:v for k,v in snapshot['values'].items() if k.startswith('tile_admission_audit.')}
        assert len(selected)==13,selected
        receipt['counts']=selected
        delta={k:snapshot['values'][k]-first['values'][k] for k in selection}
        receipt['readonlyAllocationDeltas']={k:v for k,v in delta.items() if k.startswith('readonly_allocation_')}
        receipt['attachmentTransitionDeltas']={k:v for k,v in delta.items() if k.startswith('resident_attachment_')}
        receipt['programUploadDeltas']={k:v for k,v in delta.items() if k.startswith('program_uploads.stats.')}
        receipt['completionDeltas']={k:v for k,v in delta.items() if k.startswith('queued_completion_')}
        receipt['samplerDeltas']={k:v for k,v in delta.items() if k.startswith('device_samplers.stats.')}
        receipt['descriptorArenaDeltas']={k:v for k,v in delta.items() if k.startswith('graphics_descriptor_arena.stats.')}
        receipt['commandRecyclerDeltas']={k:v for k,v in delta.items() if k.startswith(('retired_graphics_commands.stats.','retired_secondary_commands.stats.','retired_tile_wrappers.stats.'))}
        frames_low=snapshot['presentCounterBracket']['before']-first['presentCounterBracket']['after']
        frames_high=snapshot['presentCounterBracket']['after']-first['presentCounterBracket']['before']
        assert 0<frames_low<=frames_high and all(v>=0 for v in delta.values())
        draws=delta['graphics_pipeline_bundle_stats.selected_draws']
        pass_estimate=draws-delta['tile_batch_draws']+delta['tile_batch_groups']
        receipt['logicalWorkPerPresent']=dict(presentDeltaBounds=[frames_low,frames_high],draws=draws,
            groupedDraws=delta['tile_batch_draws'],groups=delta['tile_batch_groups'],
            drawPerPresentBounds=[draws/frames_high,draws/frames_low],
            renderPassEstimateBounds=[pass_estimate/frames_high,pass_estimate/frames_low],
            caveat='Ledger estimate, not a Vulkan timestamp or direct BeginRenderPass count; boundary tails and asynchronous reads remain')
        (out/'native-logcat.txt').write_bytes(p.D.call('logcat','-d','--pid',str(owner['pid']),'-T',owner['logStart']).stdout)
        (out/'after.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        receipt['completed']=True
    except BaseException as error:
        receipt['error']=dict(type=type(error).__name__,message=str(error))
        raise
    finally:
        try:
            guard.wait(timeout=guard_ms/1000+10)
            receipt['guardReleased']=guard.returncode==0
        finally:


            try:
                p.close()
            finally:
                p.restore()
                receipt['closedAndRestored']=p.state()['status']=='restored'
                with (out/'receipt.json').open('x',encoding='utf-8') as stream:
                    json.dump(receipt,stream,indent=2)
    print(json.dumps(receipt.get('counts',{}),indent=2))
if __name__=='__main__':main(sys.argv[1],len(sys.argv)==3 and sys.argv[2]=='--performance',
    len(sys.argv)==3 and sys.argv[2]=='--deep')
