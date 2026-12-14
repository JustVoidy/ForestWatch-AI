<script lang="ts">
  import { onMount, tick } from 'svelte';
  import {
    Activity, AlertOctagon, AudioLines, BarChart3, Bell, CheckCircle2, ChevronDown,
    CircleHelp, Clock3, Cpu, Download, FileAudio, FileImage, Flame, Gauge, Headphones,
    Leaf, MapPin, Menu, Radio, RefreshCw, Search, Shield, ShieldAlert, SlidersHorizontal,
    Trees, Upload, Waves, X, Zap
  } from 'lucide-svelte';

  const API = 'http://127.0.0.1:8000/api';
  let ops:any = {cases:[],sensors:[],trend:[]};
  let caseFilter = 'Open';
  let caseId = 0;
  let caseState = 'Detected';
  let caseNotes = '';
  let caseTeam = 'Unassigned';
  let simPaused = false;
  let simInFlight = false;
  let mapLayer = 'Standard';
  let coverage = false;
  let hotspots = false;
  let coverageMeters = 500;
  let notificationsRead = 0;
  $: alerts = incidents.filter(x=>x.status!=='Clear');
  $: unread = alerts.filter(x=>x.id>notificationsRead).length;
  function pauseSim(){simPaused=true;simRunning=false;simGeneration++;clearTimeout(simTimer);}
  function resumeSim(){if(simInFlight)return;simPaused=false;simRunning=true;simulationStep(++simGeneration);}
  function switchLayer(){if(!map)return;map.setLayoutProperty('osm','visibility',mapLayer==='Standard'?'visible':'none');map.setLayoutProperty('satellite','visibility',mapLayer==='Satellite'?'visible':'none');map.setLayoutProperty('terrain','visibility',mapLayer==='Terrain'?'visible':'none');}
  function drawOverlays(){
    if(!map?.getSource('sensor-overlays'))return;
    const features:any[]=[];
    for(const z of zones.filter(z=>Number.isFinite(z.latitude)&&Number.isFinite(z.longitude))){
      const info=ops.sensors.find((x:any)=>x.name===z.name);
      const ring=Array.from({length:65},(_,i)=>{const a=i*Math.PI/32;return [z.longitude+coverageMeters*Math.cos(a)/(111320*Math.cos(z.latitude*Math.PI/180)),z.latitude+coverageMeters*Math.sin(a)/111320]});
      if(coverage)features.push({type:'Feature',properties:{kind:'coverage'},geometry:{type:'Polygon',coordinates:[ring]}});
      if(hotspots&&info?.threats)features.push({type:'Feature',properties:{kind:'hotspot',weight:info.threats},geometry:{type:'Point',coordinates:[z.longitude,z.latitude]}});
    }
    map.getSource('sensor-overlays').setData({type:'FeatureCollection',features});
  }

  let caseExplanation:any = null;
  let simRunning = false;
  let simInterval = 15;
  let simScenario = 'Mixed';
  let simClip = '';
  let simTimer: ReturnType<typeof setTimeout>;
  let simGeneration = 0;
  let simCount = 0;
  let simOffline = '';
  let mapFitted = false;
  $: sensor = ops.sensors.find((x:any)=>x.name===selectedZone);
  $: chosenCase = ops.cases.find((x:any)=>x.id===caseId);
  $: openCases = ops.cases.filter((x:any)=>!['Resolved','False positive'].includes(x.state)).length;
  function selectCase(c:any){caseId=c.id;caseState=c.state;caseNotes=c.notes;caseTeam=c.team;caseExplanation=null;}
  async function saveCase(){try{await api(`/cases/${caseId}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({state:caseState,notes:caseNotes,team:caseTeam})});await refreshAll();notice='Incident updated';}catch(e:any){error=e.message;}}
  async function explainCase(){try{caseExplanation=await api(`/analysis/${chosenCase.analysis_id}/explain/${chosenCase.window_index}`);}catch(e:any){error=e.message;}}
  function stopSim(){simPaused=false;simRunning=false;simGeneration++;clearTimeout(simTimer);simOffline='';renderMap();}
  async function simulationStep(g:number){
    if(!simRunning||g!==simGeneration)return;
    simInFlight=true;
    try{
      if(simScenario==='Sensor failure'){simOffline=selectedZone;renderMap();return;}
      const candidates=simClip?[simClip]:testClips.filter(x=>simScenario==='Mixed'||(simScenario==='Fire'?/fire|crackl/i:simScenario==='Logging'?/chain|logg|saw/i:/normal|bird|rain|wind|forest/i).test(x));
      if(!candidates.length)throw new Error('Add matching audio recordings to data/external_test or select a recording.');
      const clip=candidates[simCount%candidates.length];
      const zone=zones[simCount%zones.length]?.name||selectedZone;
      const r=await fetch(`${API}/test-clips/${encodeURIComponent(clip)}`);if(!r.ok)throw new Error('Recording unavailable');
      const form=new FormData();form.append('file',new File([await r.blob()],clip));form.append('zone',zone);form.append('threshold',String(threshold));
      const result=await api('/analyze',{method:'POST',body:form});simCount++;await refreshAll();
      if(result.threat_windows)notice=`Simulation: ${result.threat_windows} threat windows at ${zone}`;
    }catch(e:any){error=e.message;stopSim();}finally{simInFlight=false;}
    if(simRunning&&g===simGeneration)simTimer=setTimeout(()=>simulationStep(g),simInterval*1000);
  }
  function startSim(){if(simRunning||busy||simInFlight)return;simPaused=false;simRunning=true;simCount=0;simulationStep(++simGeneration);}
  let activePage = 'overview';
  let health: any = null;
  let overview: any = null;
  let incidents: any[] = [];
  let zones: any[] = [];
  let selectedZone = 'Zone A - North Ridge';
  let threshold = 0.75;
  let selectedFile: File | null = null;
  let testClips: string[] = [];
  let selectedTestClip = ''; 
  let audioUrl = '';
  let analysis: any = null;
  let selectedWindow = 0;
  let explanation: any = null;
  let busy = false;
  let loading = true;
  let error = '';
  let notice = '';
  let filterStatus = 'All';
  let filterZone = 'All';
  let filterClass = 'All';
  let searchText = '';
  let latitude = '';
  let longitude = '';
  let mobileNav = false;
  let panelOpen = true;
  let panelExpanded = false;
  const workspaces = [
    {label:'Command Center', icon:Activity, pages:[{id:'overview',label:'Overview'},{id:'intel',label:'Threat intelligence'}]},
    {label:'Sensor Network', icon:Radio, pages:[{id:'sensors',label:'Sensors'}]},
    {label:'Acoustic Analysis', icon:AudioLines, pages:[{id:'analysis',label:'Analysis'}]},
    {label:'Incidents', icon:ShieldAlert, pages:[{id:'cases',label:'Management'},{id:'incidents',label:'Detection history'},{id:'notifications',label:'Notifications'}]},
    {label:'Simulation', icon:Cpu, pages:[{id:'sim',label:'Controls'},{id:'model',label:'Model information'}]}
  ];
  $: workspace = workspaces.find(w=>w.pages.some(p=>p.id===activePage)) || workspaces[0];
  async function toggleExpanded(){panelExpanded=!panelExpanded;panelOpen=true;await tick();activityChart?.resize();classChart?.resize();}

  let desktopNav = true;
  let locationOpen = false;
  let isRecording = false;
  let micStream: MediaStream | null = null;
  let micContext: AudioContext | null = null;
  let micProcessor: ScriptProcessorNode | null = null;
  let micChunks: Float32Array[] = [];
  let activityChartEl: HTMLDivElement;
  let classChartEl: HTMLDivElement;
  let activityChart: any;
  let classChart: any;
  let mapEl: HTMLDivElement;
  let map: any;
  let mapMarkers: any[] = [];

  $: filteredIncidents = incidents.filter((item) =>
    (filterStatus === 'All' || item.status === filterStatus) &&
    (filterZone === 'All' || item.zone === filterZone) &&
    (filterClass === 'All' || item.class_name === filterClass) &&
    (!searchText || `${item.clip} ${item.zone} ${item.class_name} ${item.prediction}`.toLowerCase().includes(searchText.toLowerCase()))
  );
  $: currentZone = zones.find((z) => z.name === selectedZone);
  $: if (currentZone) { latitude = currentZone.latitude ?? ''; longitude = currentZone.longitude ?? ''; }

  async function api(path: string, options: RequestInit = {}) {
    const response = await fetch(`${API}${path}`, options);
    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      try { const body = await response.json(); message = body.detail || message; } catch {}
      throw new Error(message);
    }
    const type = response.headers.get('content-type') || '';
    return type.includes('application/json') ? response.json() : response;
  }

  async function refreshAll() {
    try {
      const [h, o, i, z, t, op] = await Promise.all([
        api('/health'), api('/overview'), api('/incidents?limit=500'), api('/zones'), api('/test-clips'), api('/operations')
      ]);
      ops = op; health = h; overview = o; incidents = i.items; zones = z.items; testClips = t.items; if (!testClips.includes(selectedTestClip)) selectedTestClip = testClips[0] || ''; 
      if (!zones.some((z: any) => z.name === selectedZone)) selectedZone = zones[0]?.name || selectedZone;
      await tick();
      renderCharts(); renderMap();
    } catch (e: any) {
      error = e.message || 'Could not connect to the ForestWatch API.';
    } finally { loading = false; }
  }

  async function initCharts() {
    const echarts = await import('echarts');
    if (activityChartEl && !activityChart) activityChart = echarts.init(activityChartEl, 'dark');
    if (classChartEl && !classChart) classChart = echarts.init(classChartEl, 'dark');
    renderCharts();
  }

  function renderCharts() {
    if (!activityChart || !classChart || !overview) return;
    const activity = overview.activity || [];
    activityChart.setOption({
      backgroundColor: 'transparent', animationDuration: 650,
      tooltip: { trigger: 'axis', backgroundColor: '#101e19', borderColor: '#294239', textStyle: { color: '#e7f2eb' } },
      legend: { top: 0, right: 4, textStyle: { color: '#8da69a', fontSize: 10 }, itemWidth: 8, itemHeight: 8 },
      grid: { left: 35, right: 12, top: 35, bottom: 25 },
      xAxis: { type: 'category', boundaryGap: false, data: activity.map((x: any) => x.time.slice(11)), axisLabel: { color: '#70877c', fontSize: 10 }, axisLine: { lineStyle: { color: '#263a32' } }, axisTick: { show: false } },
      yAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { color: '#1c3028', type: 'dashed' } }, axisLabel: { color: '#70877c', fontSize: 10 } },
      series: [
        { name: 'Threat', type: 'line', smooth: true, symbol: 'none', data: activity.map((x: any) => x.alerts), lineStyle: { width: 2, color: '#f27b55' }, areaStyle: { color: 'rgba(242,123,85,.10)' } },
        { name: 'Clear', type: 'line', smooth: true, symbol: 'none', data: activity.map((x: any) => x.clear), lineStyle: { width: 2, color: '#61bd8c' } },
        { name: 'Review', type: 'line', smooth: true, symbol: 'none', data: activity.map((x: any) => x.uncertain), lineStyle: { width: 2, color: '#e6b65d' } }
      ]
    });
    const counts = overview.class_counts || {};
    classChart.setOption({
      backgroundColor: 'transparent', tooltip: { trigger: 'item', backgroundColor: '#101e19', borderColor: '#294239', textStyle: { color: '#e7f2eb' } },
      series: [{ type: 'pie', radius: ['57%', '79%'], center: ['50%', '52%'], avoidLabelOverlap: true, label: { show: false }, itemStyle: { borderColor: '#101c17', borderWidth: 4 }, data: [
        { name: 'Logging threat', value: counts.Logging_Threat || 0, itemStyle: { color: '#e5a34d' } },
        { name: 'Fire', value: counts.Fire || 0, itemStyle: { color: '#ed725b' } },
        { name: 'Normal forest', value: counts.Normal_Forest || 0, itemStyle: { color: '#5db58a' } }
      ] }]
    });
  }

  async function initMap() {
    const maplibre = await import('maplibre-gl');
    await import('maplibre-gl/dist/maplibre-gl.css');
    if (!mapEl || map) return;
    map = new maplibre.Map({
      container: mapEl,
      style: { version: 8, sources: { osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, attribution: '© OpenStreetMap contributors' } }, layers: [{ id: 'osm', type: 'raster', source: 'osm' }] },
      center: [78.90, 29.51], zoom: 10, attributionControl: true
    });
    map.on('load', ()=>{
      map.addSource('satellite',{type:'raster',tiles:['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],tileSize:256,attribution:'Esri World Imagery'});
      map.addLayer({id:'satellite',type:'raster',source:'satellite',layout:{visibility:'none'}});
      map.addSource('terrain',{type:'raster',tiles:['https://a.tile.opentopomap.org/{z}/{x}/{y}.png'],tileSize:256,maxzoom:17,attribution:'© OpenStreetMap contributors, SRTM | OpenTopoMap (CC-BY-SA)'});
      map.addLayer({id:'terrain',type:'raster',source:'terrain',layout:{visibility:'none'}});
      map.addSource('sensor-overlays',{type:'geojson',data:{type:'FeatureCollection',features:[]}});
      map.addLayer({id:'coverage-fill',type:'fill',source:'sensor-overlays',filter:['==',['get','kind'],'coverage'],paint:{'fill-color':'#4ade80','fill-opacity':0.15}});
      map.addLayer({id:'coverage-line',type:'line',source:'sensor-overlays',filter:['==',['get','kind'],'coverage'],paint:{'line-color':'#4ade80','line-dasharray':[2,2]}});
      map.addLayer({id:'threat-heat',type:'heatmap',source:'sensor-overlays',filter:['==',['get','kind'],'hotspot'],paint:{'heatmap-weight':['interpolate',['linear'],['get','weight'],0,0,20,1],'heatmap-radius':45,'heatmap-opacity':0.7}});
      switchLayer();renderMap();
    });
  }

  async function renderMap() {
    if (!map || !zones.length) return;
    const maplibre = await import('maplibre-gl');
    mapMarkers.forEach((m) => m.remove()); mapMarkers = [];
    const located = zones.filter((z) => Number.isFinite(z.latitude) && Number.isFinite(z.longitude));
    located.forEach((z) => {
      const node = document.createElement('div'); node.className = 'map-node';
      node.innerHTML = '<span></span>';
      const info=ops.sensors.find((x:any)=>x.name===z.name);
      const color=simOffline===z.name?'#777':info?.open_cases?'#ef625b':info?.latest?.status==='Uncertain'?'#eab64f':info?.latest?'#68bd7c':'#9aa6b2';
      node.style.cssText=`width:18px;height:18px;border-radius:50%;border:2px solid white;background:${color};box-shadow:0 0 0 7px ${color}44;cursor:pointer`;
      node.setAttribute('role','button');node.tabIndex=0;node.setAttribute('aria-label',z.name);
      const open=()=>{selectedZone=z.name;nav('sensors');panelOpen=true;};node.onclick=open;node.onkeydown=(e)=>{if(e.key==='Enter')open();};
      const marker = new maplibre.Marker({ element: node }).setLngLat([z.longitude, z.latitude]).setPopup(new maplibre.Popup({ offset: 18 }).setHTML(`<strong>${z.name}</strong><br/><small>Sensor zone · demonstration unless deployed</small>`)).addTo(map);
      mapMarkers.push(marker);
    });
    drawOverlays();
    if(mapFitted)return; if(located.length)mapFitted=true;
    if (located.length === 1) map.flyTo({ center: [located[0].longitude, located[0].latitude], zoom: 10, duration: 800 });
    else if (located.length > 1) {
      const bounds = new maplibre.LngLatBounds(); located.forEach((z) => bounds.extend([z.longitude, z.latitude]));
      map.fitBounds(bounds, { padding: 60, maxZoom: 11, duration: 800 });
    }
  }

  function chooseFile(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    selectedFile = input.files?.[0] || null;
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = selectedFile ? URL.createObjectURL(selectedFile) : '';
    analysis = null; explanation = null; error = ''; notice = '';
  }

  function useAudioFile(file: File) {
    selectedFile = file;
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = URL.createObjectURL(file);
    analysis = null; explanation = null; error = ''; notice = '';
  }

  async function startMicrophone() {
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone capture is not available in this browser.');
      micStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false } });
      micContext = new AudioContext();
      const source = micContext.createMediaStreamSource(micStream);
      micProcessor = micContext.createScriptProcessor(4096, 1, 1);
      micChunks = [];
      micProcessor.onaudioprocess = (event) => {
        const input = event.inputBuffer.getChannelData(0);
        micChunks.push(new Float32Array(input));
        event.outputBuffer.getChannelData(0).fill(0);
      };
      source.connect(micProcessor); micProcessor.connect(micContext.destination);
      isRecording = true; error = ''; notice = 'Microphone capture started';
    } catch (e: any) { error = e.message || 'Could not access the microphone.'; }
  }

  function encodeWav(samples: Float32Array, sampleRate: number): Blob {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);
    const write = (offset: number, value: string) => { for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i)); };
    write(0, 'RIFF'); view.setUint32(4, 36 + samples.length * 2, true); write(8, 'WAVE');
    write(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
    write(36, 'data'); view.setUint32(40, samples.length * 2, true);
    let offset = 44;
    for (let i = 0; i < samples.length; i++, offset += 2) { const value = Math.max(-1, Math.min(1, samples[i])); view.setInt16(offset, value < 0 ? value * 0x8000 : value * 0x7fff, true); }
    return new Blob([buffer], { type: 'audio/wav' });
  }

  async function stopMicrophone() {
    if (!isRecording) return;
    isRecording = false;
    micProcessor?.disconnect(); micStream?.getTracks().forEach((track) => track.stop());
    const sampleRate = micContext?.sampleRate || 44100;
    const length = micChunks.reduce((sum, chunk) => sum + chunk.length, 0);
    const samples = new Float32Array(length); let offset = 0;
    for (const chunk of micChunks) { samples.set(chunk, offset); offset += chunk.length; }
    await micContext?.close(); micProcessor = null; micContext = null; micStream = null;
    if (samples.length) useAudioFile(new File([encodeWav(samples, sampleRate)], `microphone_${new Date().toISOString().replace(/[:.]/g, '-')}.wav`, { type: 'audio/wav' }));
    notice = `Microphone recording ready · ${(samples.length / sampleRate).toFixed(1)} seconds`;
  }

  async function loadTestClip() {
    if (!selectedTestClip) return;
    try {
      const response = await fetch(`${API}/test-clips/${encodeURIComponent(selectedTestClip)}`);
      if (!response.ok) throw new Error('Could not load the selected test clip.');
      useAudioFile(new File([await response.blob()], selectedTestClip));
      notice = `Loaded test recording · ${selectedTestClip}`;
    } catch (e: any) { error = e.message; }
  }

  async function runAnalysis() {
    if (!selectedFile) { error = 'Choose an audio recording first.'; return; }
    busy = true; error = ''; notice = ''; explanation = null;
    const form = new FormData(); form.append('file', selectedFile); form.append('zone', selectedZone); form.append('threshold', String(threshold));
    try {
      analysis = await api('/analyze', { method: 'POST', body: form });
      selectedWindow = Math.max(0, analysis.results.findIndex((x: any) => x.status === 'ALERT'));
      notice = `Analysis complete · ${analysis.windows_analysed} audio window${analysis.windows_analysed === 1 ? '' : 's'} processed`;
      activePage = 'analysis';
      await refreshAll();
    } catch (e: any) { error = e.message; }
    finally { busy = false; }
  }

  async function loadExplanation() {
    if (!analysis) return;
    busy = true; error = '';
    try { explanation = await api(`/analysis/${analysis.analysis_id}/explain/${selectedWindow}`); }
    catch (e: any) { error = e.message; }
    finally { busy = false; }
  }

  function downloadBase64(base64: string, filename: string, mime = 'image/png') {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: mime }));
    const a = document.createElement('a'); a.href = url; a.download = filename; a.click(); URL.revokeObjectURL(url);
  }

  async function saveZone() {
    if (latitude === '' || longitude === '') { error = 'Enter both latitude and longitude.'; return; }
    try {
      await api(`/zones/${encodeURIComponent(selectedZone)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ latitude: Number(latitude), longitude: Number(longitude) }) });
      notice = `Location saved for ${selectedZone}`; error = ''; await refreshAll();
    } catch (e: any) { error = e.message; }
  }

  async function exportCsv() {
    try { const response = await api('/incidents/export.csv'); const blob = await response.blob(); const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'forestwatch_incidents.csv'; a.click(); URL.revokeObjectURL(url); }
    catch (e: any) { error = e.message; }
  }

  function nav(page: string) { activePage = page; mobileNav = false; panelOpen=true; if(page==='overview')tick().then(()=>{activityChart?.dispose();classChart?.dispose();activityChart=null;classChart=null;initCharts();}); }

  onMount(() => {
    let disposed=false;
    (async()=>{
    await refreshAll();
    await tick();
    await initCharts(); await initMap();
    if(!disposed)window.addEventListener('resize', resize);
    })();
    const resize = () => { activityChart?.resize(); classChart?.resize(); map?.resize(); };
    return () => { disposed=true; stopSim(); window.removeEventListener('resize', resize); activityChart?.dispose(); classChart?.dispose(); map?.remove(); if (audioUrl) URL.revokeObjectURL(audioUrl); micProcessor?.disconnect(); micStream?.getTracks().forEach((track) => track.stop()); micContext?.close(); };
  });
</script>

<svelte:head>
  <title>ForestWatch · Ranger Command</title>
  <meta name="description" content="Forest acoustic threat monitoring and explainable AI command center." />
</svelte:head>

<div class="app-shell map-command-layout" class:nav-hidden={!desktopNav} class:panel-hidden={!panelOpen} class:panel-expanded={panelExpanded}>
  <div bind:this={mapEl} class="map-view map-stage"></div>
  <div class="map-hud"><span class="hud-kicker">FORESTWATCH / GEOSPATIAL</span><strong>FIELD SENSOR NETWORK</strong><small>{zones.filter((z) => Number.isFinite(z.latitude) && Number.isFinite(z.longitude)).length} LOCATED ZONES · {zones.length} CONFIGURED</small></div>
  {#if zones.length && !zones.some((z) => Number.isFinite(z.latitude) && Number.isFinite(z.longitude))}<div class="map-empty-overlay"><MapPin size={18}/><strong>NO SENSOR POSITIONS CONFIGURED</strong><span>Enter real latitude and longitude values in the location card.</span></div>{/if}
  <div class="map-tools"><select aria-label="Map layer" bind:value={mapLayer} on:change={switchLayer}><option>Standard</option><option>Satellite</option><option>Terrain</option></select><label><input type="checkbox" bind:checked={coverage} on:change={drawOverlays}/> Estimated coverage</label><label><input type="checkbox" bind:checked={hotspots} on:change={drawOverlays}/> Threat heatmap</label>{#if coverage}<label>Radius (m) <input type="number" min="50" max="5000" bind:value={coverageMeters} on:change={()=>{coverageMeters=Math.max(50,Math.min(5000,coverageMeters||500));drawOverlays();}}/></label>{/if}<button on:click={()=>map?.flyTo({center:[78.90,29.51],zoom:10})}>Recenter</button></div><div class="map-legend"><span><i class="legend-node normal-node"></i> MONITORING ZONE</span><span><i class="legend-node alert-node"></i> THREAT EVENT</span><small>Default positions are demonstration locations in Corbett Tiger Reserve.</small></div>
  <button class="location-toggle" on:click={() => locationOpen = !locationOpen}><MapPin size={16}/> Sensor locations</button>
  <div class="map-location-card" class:location-open={locationOpen}><div class="map-card-title"><MapPin size={14}/> SENSOR LOCATION CONFIGURATION</div><label>ACTIVE ZONE<select bind:value={selectedZone}>{#each zones as z}<option value={z.name}>{z.name}</option>{/each}</select></label><div class="coordinate-fields"><input aria-label="Latitude" placeholder="Latitude" type="number" step="any" bind:value={latitude}/><input aria-label="Longitude" placeholder="Longitude" type="number" step="any" bind:value={longitude}/></div><button class="small-action" on:click={saveZone}>SAVE SENSOR POSITION</button></div>
  <aside class:mobile-open={mobileNav} class="sidebar">
    <div class="brand"><div class="brand-mark"><Trees size={22} strokeWidth={1.8}/></div><div><strong>FOREST<span>WATCH</span></strong><small>RANGER OPERATIONS</small></div><button class="mobile-close" on:click={() => mobileNav = false}><X size={18}/></button></div>
    <div class="station-label">OPERATIONS CONSOLE</div>
    <nav aria-label="Main navigation">
      {#each workspaces as w}
        <button title={w.label} aria-label={w.label} class:active={workspace===w} on:click={()=>nav(w.pages[0].id)}><svelte:component this={w.icon} size={19}/><span>{w.label}</span>{#if w.label==='Incidents' && openCases}<i class="nav-count">{openCases}</i>{/if}</button>
      {/each}
    </nav>
    <div class="sidebar-spacer"></div>
    <div class="station-card">
      <div class="station-card-top"><span class:offline={!health?.model_ready} class="live-dot" title={health?.model_ready ? "AI core ready" : "Model unavailable"}></span> STATION STATUS</div>
      <strong>{health?.model_ready ? 'AI CORE READY' : 'MODEL UNAVAILABLE'}</strong>
      <small>{health?.device ? `Inference · ${health.device.toUpperCase()}` : 'Waiting for API connection'}</small>
      <div class="station-line"><span>MODEL</span><b>{health?.model_ready ? 'LOADED' : 'OFFLINE'}</b></div>
      <div class="station-line"><span>CLASSIFIER</span><b>RESNET-18</b></div>
      <div class="station-line"><span>XAI ENGINE</span><b>GRAD-CAM</b></div>
    </div>
    <div class="sidebar-footer"><span>FORESTWATCH SYSTEMS</span><span>BUILD 1.0.0</span></div>
  </aside>

  <main class="main-area">
    <header class="topbar">
      <div class="topbar-left"><button class="menu-btn" title={desktopNav ? "Collapse navigation" : "Expand navigation"} aria-label="Toggle navigation" on:click={() => { if (window.innerWidth <= 760) mobileNav = !mobileNav; else desktopNav = !desktopNav; }}><Menu size={19}/></button><div class="breadcrumb">FIELD OPERATIONS <span>/</span> <b>{activePage === 'overview' ? 'COMMAND OVERVIEW' : activePage === 'analysis' ? 'ACOUSTIC ANALYSIS' : activePage === 'incidents' ? 'INCIDENT REGISTER' : activePage.toUpperCase()}</b></div></div>
      <div class="topbar-right"><button class="panel-toggle expand-toggle" aria-pressed={panelExpanded} on:click={toggleExpanded}>{panelExpanded ? "Restore panel" : "Expand panel"}</button><button class="panel-toggle" on:click={async () => { panelOpen = !panelOpen; await tick(); activityChart?.resize(); classChart?.resize(); }}>{panelOpen ? "Hide panel" : "Show panel"}</button><div class="connection"><span class:offline={!health?.model_ready} class="live-dot"></span>{health?.model_ready ? 'API CONNECTED' : 'API DISCONNECTED'}</div><div class="topbar-divider"></div><div class="station-id"><span>STATION ID</span><b>FW-01</b></div><button class="icon-button" title="Refresh data" on:click={refreshAll}><RefreshCw size={16}/></button></div>
    </header>

    <div class="content-wrap">
      {#if workspace.pages.length>1}<div class="workspace-tabs" aria-label="Workspace views">{#each workspace.pages as view}<button class:active={activePage===view.id} aria-pressed={activePage===view.id} on:click={()=>nav(view.id)}>{view.label}{#if view.id==='notifications' && unread}<i class="nav-count">{unread}</i>{/if}</button>{/each}</div>{/if}
      <div class="page-heading"><div><div class="eyebrow"><span class="eyebrow-line"></span> CONSERVATION INTELLIGENCE NETWORK</div><h1>{activePage === 'overview' ? 'Command overview' : activePage === 'analysis' ? 'Acoustic analysis' : activePage === 'incidents' ? 'Incident register' : activePage==='sensors'?'Sensor network':activePage==='cases'?'Incident management':activePage==='intel'?'Threat intelligence':activePage==='sim'?'Simulation':activePage==='notifications'?'Notifications':'Model intelligence'}</h1><p>{activePage === 'overview' ? 'Situational awareness across monitored forest zones.' : activePage === 'analysis' ? 'Inspect audio evidence, model predictions and explainability.' : activePage === 'incidents' ? 'Review, filter and export acoustic detection records.' : 'Forest surveillance operations and review.'}</p></div><div class="heading-meta"><div class="meta-label">CONFIDENCE GATE</div><div class="meta-value">{Math.round(threshold * 100)}<small>%</small></div><div class="meta-note">MANUAL REVIEW BELOW THRESHOLD</div></div></div>

      {#if error}<div class="notice error-notice"><AlertOctagon size={17}/><span>{error}</span><button on:click={() => error = ''}><X size={15}/></button></div>{/if}
      {#if notice}<div class="notice success-notice"><CheckCircle2 size={17}/><span>{notice}</span><button on:click={() => notice = ''}><X size={15}/></button></div>{/if}

      {#if loading}
        <div class="loading-state"><div class="loader"></div><span>INITIALISING COMMAND SYSTEM</span></div>
      {:else if activePage === 'overview'}
        <section class="metrics-grid">
          <div class="metric-card"><div class="metric-top"><span>WINDOWS ANALYSED</span><div class="metric-icon green"><AudioLines size={17}/></div></div><div class="metric-value">{(overview?.windows_analysed || 0).toLocaleString()}</div><div class="metric-foot"><span class="metric-mark green-mark"></span>Recorded inference windows</div></div>
          <div class="metric-card"><div class="metric-top"><span>THREAT DETECTIONS</span><div class="metric-icon orange"><ShieldAlert size={17}/></div></div><div class="metric-value">{(overview?.threat_alerts || 0).toLocaleString()}</div><div class="metric-foot"><span class="metric-mark orange-mark"></span>Logging / fire classifications</div></div>
          <div class="metric-card"><div class="metric-top"><span>AVG. INFERENCE</span><div class="metric-icon blue"><Gauge size={17}/></div></div><div class="metric-value">{(overview?.average_inference_ms || 0).toFixed(1)}<small> ms</small></div><div class="metric-foot"><span class="metric-mark blue-mark"></span>Per 5-second audio window</div></div>
          <div class="metric-card"><div class="metric-top"><span>NEEDS REVIEW</span><div class="metric-icon yellow"><CircleHelp size={17}/></div></div><div class="metric-value">{(overview?.uncertain || 0).toLocaleString()}</div><div class="metric-foot"><span class="metric-mark yellow-mark"></span>Below confidence threshold</div></div>
        </section>

        <section class="overview-grid">
          <div class="panel activity-panel"><div class="panel-header"><div><div class="panel-kicker">DETECTION TELEMETRY</div><h2>Activity timeline</h2></div><span class="panel-chip"><span class="live-dot"></span> SESSION HISTORY</span></div><div bind:this={activityChartEl} class="chart activity-chart"></div><div class="panel-foot"><span>Aggregated from analysed audio windows</span><span>{overview?.activity?.length || 0} TIME BUCKETS</span></div></div>
          <div class="panel distribution-panel"><div class="panel-header"><div><div class="panel-kicker">CLASSIFICATION PROFILE</div><h2>Class distribution</h2></div><BarChart3 size={17} class="subtle-icon"/></div><div class="donut-wrap"><div bind:this={classChartEl} class="chart donut-chart"></div><div class="donut-center"><strong>{overview?.windows_analysed || 0}</strong><small>TOTAL</small></div></div><div class="legend-list"><div><i class="legend-dot logging"></i><span>Logging threat</span><b>{overview?.class_counts?.Logging_Threat || 0}</b></div><div><i class="legend-dot fire"></i><span>Fire</span><b>{overview?.class_counts?.Fire || 0}</b></div><div><i class="legend-dot normal"></i><span>Normal forest</span><b>{overview?.class_counts?.Normal_Forest || 0}</b></div></div></div>
        </section>

        <section class="lower-grid">
          <div class="panel recent-panel"><div class="panel-header"><div><div class="panel-kicker">FIELD EVENT FEED</div><h2>Recent detections</h2></div><button class="text-action" on:click={() => nav('incidents')}>VIEW REGISTER <span>↗</span></button></div>{#if (overview?.recent_incidents || []).length}<div class="recent-list">{#each overview.recent_incidents as item}<div class="recent-item"><div class="event-symbol" class:alert-symbol={item.status === 'ALERT'} class:review-symbol={item.status === 'Uncertain'}>{#if item.class_name === 'Fire'}<Flame size={16}/>{:else if item.status === 'ALERT'}<AlertOctagon size={16}/>{:else}<Waves size={16}/>{/if}</div><div class="event-main"><strong>{item.class_name.replace('_', ' ')}</strong><small>{item.zone} · {item.window_label}</small></div><div class="event-side"><span class:status-alert={item.status === 'ALERT'} class:status-review={item.status === 'Uncertain'} class:status-clear={item.status === 'Clear'}>{item.status}</span><small>{item.confidence.toFixed(1)}%</small></div></div>{/each}</div>{:else}<div class="empty-state"><AudioLines size={25}/><strong>No detections recorded</strong><span>Run an audio analysis to populate the event feed.</span><button class="primary-button compact" on:click={() => nav('analysis')}>ANALYSE AUDIO</button></div>{/if}</div>
        </section>
        <section class="command-strip"><div class="strip-icon"><Radio size={20}/></div><div><strong>Acoustic monitoring station</strong><span>Upload a field recording to run the ResNet-18 detection pipeline and inspect Grad-CAM evidence.</span></div><button class="primary-button" on:click={() => nav('analysis')}>OPEN ANALYSIS <span>→</span></button></section>

      {:else if activePage === 'sensors'}
        <section class="panel ops-panel"><h2>Configured sensors</h2><p>Demonstration locations · no physical telemetry connected</p>{#each ops.sensors as z,i}<button class="ops-item" on:click={()=>{selectedZone=z.name;map?.flyTo({center:[z.longitude,z.latitude],zoom:12});}}><b>FW-0{i+1} · {z.name}</b><span>{simOffline===z.name?'Simulated offline':z.open_cases?'Open threat':z.latest?.status||'No recordings'}</span></button>{/each}</section>
        {#if sensor}<section class="panel ops-panel"><h2>{sensor.name}</h2><p>{sensor.latitude}, {sensor.longitude}</p><p>Virtual sensor · {simOffline===sensor.name?'Simulated offline':simRunning?'Simulated connected':'Standby'}</p><p>Battery (simulated): {Math.max(0,100-Math.floor(simCount/Math.max(1,zones.length)))}% · Last activity is recording time, not a physical heartbeat.</p><p>Last recording: {sensor.latest?.timestamp||'None'}</p><p>Latest classification: {sensor.latest?.prediction||'Not analysed'} · {sensor.latest?.confidence??'—'}%</p><p>Windows: {sensor.detections} · Threat windows: {sensor.threats} · Open incidents: {sensor.open_cases}</p><h3>Recent acoustic activity</h3><div class="activity-strip">{#each incidents.filter(x=>x.zone===sensor.name).slice(0,48).reverse() as x}<span title={`${x.timestamp} · ${x.status}`} style={`background:${x.status==='ALERT'?'#ef625b':x.status==='Uncertain'?'#eab64f':'#68bd7c'}`}></span>{/each}</div><small>Oldest → newest · latest 48 recorded windows</small><button class="primary-button" on:click={()=>{filterZone=sensor.name;nav('incidents');}}>Detection history</button></section>{/if}
      {:else if activePage === 'cases'}
        <section class="panel ops-panel"><h2>Incident queue · {openCases} open</h2><a class="small-action" href={`${API}/cases-export.csv`}>Export managed incidents CSV</a><select bind:value={caseFilter}><option>Open</option><option>All</option><option>Resolved</option><option>False positive</option></select>{#each ops.cases.filter((c:any)=>caseFilter==='All'||(caseFilter==='Open'?!['Resolved','False positive'].includes(c.state):c.state===caseFilter)) as c}<button class="ops-item" on:click={()=>selectCase(c)}><b>INC-{c.id} · {c.class_name.replace('_',' ')}</b><span>{c.zone} · {c.state} · {c.hits} windows</span></button>{:else}<p>No matching incidents.</p>{/each}</section>
        {#if chosenCase}<section class="panel ops-panel"><h2>INC-{chosenCase.id}</h2><p>{chosenCase.zone} · {chosenCase.confidence}% initial confidence</p><p>{chosenCase.first_seen} · {chosenCase.clip} · {chosenCase.window_label}</p><label>Incident state<select bind:value={caseState}>{#each ['Detected','Acknowledged','Investigating','Resolved','False positive'] as state}<option>{state}</option>{/each}</select></label><label>Simulated response team<select bind:value={caseTeam}>{#each ['Unassigned','Ranger Alpha','Ranger Bravo','Fire Response'] as team}<option>{team}</option>{/each}</select></label><label>Investigation notes<textarea bind:value={caseNotes} rows="4"></textarea></label><button class="primary-button" on:click={saveCase}>Save incident</button><audio controls src={`${API}/evidence/${chosenCase.analysis_id}`}></audio><button class="small-action" on:click={explainCase}>Inspect / retain Grad-CAM</button><h3>Incident timeline</h3><p>{chosenCase.first_seen} · Detected</p>{#each chosenCase.timeline||[] as event}<p>{new Date(event.timestamp).toLocaleString()} · {event.description}</p>{/each}<p>Latest detection: {chosenCase.last_seen} · {chosenCase.hits} windows</p>{#if caseExplanation}<img alt="Grad-CAM evidence" src={`data:image/png;base64,${caseExplanation.image_base64}`}/>{/if}</section>{/if}
      {:else if activePage === 'intel'}
        <section class="metrics-grid"><div class="metric-card"><span>OPEN INCIDENTS</span><div class="metric-value">{openCases}</div></div><div class="metric-card"><span>RESOLVED</span><div class="metric-value">{ops.cases.filter((c:any)=>c.state==='Resolved').length}</div></div></section>
        <section class="panel ops-panel"><h2>Threat hotspots</h2><p>Recorded threat windows by sensor, not measured geographic coverage.</p>{#each [...ops.sensors].sort((a:any,b:any)=>b.threats-a.threats) as z}<button class="ops-item" on:click={()=>{selectedZone=z.name;nav('sensors');}}><b>{z.name}</b><span>{z.threats} threat windows</span><progress max={Math.max(1,overview?.threat_alerts||0)} value={z.threats}></progress></button>{/each}</section><section class="panel ops-panel"><h2>Daily threat activity</h2>{#each ops.trend as t}<div class="ops-item"><b>{t.day} · {t.class_name.replace('_',' ')}</b><span>{t.count} windows · {t.confidence}% mean confidence</span></div>{:else}<p>No threat detections yet.</p>{/each}</section>
      {:else if activePage === 'notifications'}
        <section class="panel ops-panel"><h2>Detection notifications</h2><button class="small-action" on:click={()=>notificationsRead=Math.max(0,...alerts.map(x=>x.id))}>Mark all read</button>{#if simOffline}<p>Simulated connection lost · {simOffline}</p>{/if}{#each alerts as x}<button class="ops-item" on:click={()=>{selectedZone=x.zone;nav('sensors');}}><b>{x.status} · {x.prediction}</b><span>{x.zone} · {new Date(x.timestamp).toLocaleString()} · {x.confidence}%</span></button>{:else}<p>No threat or uncertain notifications.</p>{/each}</section>
      {:else if activePage === 'sim'}
        <section class="panel ops-panel"><h2>Recording replay simulator</h2><p>Simulated sensor input; actual model predictions. Keep this browser tab open.</p><label>Scenario<select bind:value={simScenario} disabled={simRunning||simPaused||simInFlight}>{#each ['Mixed','Normal','Logging','Fire','Sensor failure'] as mode}<option>{mode}</option>{/each}</select></label><label>Recording override<select bind:value={simClip} disabled={simRunning||simPaused||simInFlight}><option value="">Automatic filename matching</option>{#each testClips as clip}<option value={clip}>{clip}</option>{/each}</select></label><label>Delay after each analysis<select bind:value={simInterval} disabled={simRunning||simPaused||simInFlight}>{#each [5,15,30] as sec}<option value={sec}>{sec} seconds</option>{/each}</select></label><p>{testClips.length} recordings available · {simCount} processed this run</p>{#if !testClips.length}<p>Add WAV, MP3, OGG or FLAC files to data/external_test, then refresh.</p>{/if}<button class="primary-button" disabled={simInFlight&&!simRunning} on:click={simRunning?pauseSim:simPaused?resumeSim:startSim}>{simRunning?'Pause':simPaused?'Resume':'Start simulation'}</button><button class="small-action" on:click={stopSim}>Stop</button><p>{simRunning?'Simulation running':simPaused?'Paused':'Simulation stopped'} · in-flight analysis may finish after pause or stop.</p></section>
      {:else if activePage === 'analysis'}
        <section class="analysis-layout">
          <div class="panel ingest-panel"><div class="panel-header"><div><div class="panel-kicker">EVIDENCE INGESTION</div><h2>Audio source</h2></div><span class="panel-chip">5 SEC WINDOWS</span></div>
            <label class="drop-zone" for="audio-file"><input id="audio-file" type="file" accept=".wav,.mp3,.ogg,.flac,audio/*" on:change={chooseFile}/><div class="upload-symbol"><Upload size={23}/></div><strong>{selectedFile ? selectedFile.name : 'Select field recording'}</strong><span>{selectedFile ? `${(selectedFile.size / 1024 / 1024).toFixed(2)} MB · Ready for analysis` : 'Drop audio here or browse your device'}</span><small>WAV · MP3 · OGG · FLAC</small></label>
            {#if testClips.length}<div class="test-library"><select aria-label="External test recording" bind:value={selectedTestClip}>{#each testClips as clip}<option value={clip}>{clip}</option>{/each}</select><button class="small-action" on:click={loadTestClip}>LOAD TEST CLIP</button></div>{/if}
            <div class="mic-actions">{#if isRecording}<span class="recording-indicator"><i></i> RECORDING IN PROGRESS</span><button class="record-button stop" on:click={stopMicrophone}><span></span> STOP & USE RECORDING</button>{:else}<button class="record-button" on:click={startMicrophone}><Headphones size={14}/> RECORD FROM MICROPHONE</button>{/if}</div>
            {#if audioUrl}<audio class="audio-player" controls src={audioUrl}></audio>{/if}
            <div class="form-row"><label>MONITORING ZONE<select bind:value={selectedZone}>{#each zones as z}<option value={z.name}>{z.name}</option>{/each}</select></label><label>CONFIDENCE GATE <strong>{Math.round(threshold * 100)}%</strong><input class="threshold-slider" type="range" min="0.5" max="0.95" step="0.05" bind:value={threshold}/></label></div>
            <div class="threshold-note"><CircleHelp size={14}/> Predictions below the selected threshold are marked for manual review.</div>
            <button class="primary-button analyze-button" disabled={!selectedFile || busy || !health?.model_ready} on:click={runAnalysis}>{#if busy}<span class="button-spinner"></span> PROCESSING AUDIO{:else}<Zap size={17}/> RUN ACOUSTIC ANALYSIS{/if}</button>
          </div>
          <div class="panel pipeline-panel"><div class="panel-header"><div><div class="panel-kicker">INFERENCE PIPELINE</div><h2>Signal processing chain</h2></div><Activity size={17} class="subtle-icon"/></div><div class="pipeline"><div class="pipeline-step"><div class="pipeline-icon"><FileAudio size={17}/></div><div><strong>Audio ingestion</strong><small>Mono conversion · 22.05 kHz</small></div><span class="step-state">01</span></div><div class="pipeline-connector"></div><div class="pipeline-step"><div class="pipeline-icon"><Waves size={17}/></div><div><strong>Log-Mel transform</strong><small>128 mel bands · 224 × 224</small></div><span class="step-state">02</span></div><div class="pipeline-connector"></div><div class="pipeline-step"><div class="pipeline-icon"><Cpu size={17}/></div><div><strong>ResNet-18 inference</strong><small>3-class probability output</small></div><span class="step-state">03</span></div><div class="pipeline-connector"></div><div class="pipeline-step"><div class="pipeline-icon"><Activity size={17}/></div><div><strong>Confidence gate</strong><small>Manual review below threshold</small></div><span class="step-state">04</span></div><div class="pipeline-connector"></div><div class="pipeline-step"><div class="pipeline-icon"><Activity size={17}/></div><div><strong>Grad-CAM explanation</strong><small>Visual evidence on demand</small></div><span class="step-state">05</span></div></div><div class="pipeline-foot"><Shield size={15}/> Decision support only · verify alerts in the field.</div></div>
        </section>
        {#if analysis}
          <section class="panel results-panel"><div class="panel-header"><div><div class="panel-kicker">ANALYSIS OUTPUT · {analysis.analysis_id}</div><h2>Window-level detections</h2></div><span class="panel-chip">{analysis.clip}</span></div><div class="result-summary"><div><small>RECORDING DURATION</small><strong>{analysis.duration_sec}s</strong></div><div><small>WINDOWS PROCESSED</small><strong>{analysis.windows_analysed}</strong></div><div><small>THREAT WINDOWS</small><strong class="text-orange">{analysis.threat_windows}</strong></div><div><small>SAMPLE RATE</small><strong>{(analysis.sample_rate / 1000).toFixed(2)} kHz</strong></div></div><div class="window-list">{#each analysis.results as item, i}<button class="window-row" class:selected-window={selectedWindow === i} on:click={() => { selectedWindow = i; explanation = null; }}><span class="window-index">{String(i + 1).padStart(2, '0')}</span><span class="window-name"><strong>{item.window_label}</strong><small>{item.class_name.replace('_', ' ')}</small></span><span class="window-confidence"><b>{item.confidence.toFixed(1)}%</b><div class="confidence-track"><i style={`width:${item.confidence}%`}></i></div></span><span class:status-alert={item.status === 'ALERT'} class:status-review={item.status === 'Uncertain'} class:status-clear={item.status === 'Clear'} class="status-tag">{item.status}</span><ChevronDown size={15}/></button>{/each}</div></section>
          <section class="panel xai-panel"><div class="panel-header"><div><div class="panel-kicker">EXPLAINABLE ARTIFICIAL INTELLIGENCE</div><h2>Grad-CAM evidence inspection</h2></div><span class="panel-chip">WINDOW {selectedWindow + 1}</span></div><div class="xai-intro"><div><strong>{analysis.results[selectedWindow]?.class_name.replace('_', ' ')}</strong><span>{analysis.results[selectedWindow]?.window_label} · {analysis.results[selectedWindow]?.confidence.toFixed(1)}% confidence</span></div><button class="outline-button" disabled={busy} on:click={loadExplanation}>{#if busy}<span class="button-spinner"></span> GENERATING{:else}<Activity size={15}/> GENERATE EXPLANATION{/if}</button></div>{#if explanation}<div class="xai-image-wrap"><img alt="Log-Mel spectrogram and Grad-CAM explanation" src={`data:image/png;base64,${explanation.image_base64}`}/></div><div class="xai-actions"><span><CheckCircle2 size={14}/> Evidence generated from selected audio window</span><button class="small-action" on:click={() => downloadBase64(explanation.image_base64, `forestwatch_${analysis.analysis_id}_window${selectedWindow + 1}.png`)}><Download size={14}/> EXPORT PNG</button><button class="small-action" on:click={() => downloadBase64(btoa(unescape(encodeURIComponent(JSON.stringify(explanation.metadata, null, 2)))), `forestwatch_${analysis.analysis_id}_incident.json`, 'application/json')}><Download size={14}/> EXPORT JSON</button></div>{:else}<div class="xai-placeholder"><div class="xai-placeholder-icon"><Activity size={24}/></div><strong>Explanation not yet generated</strong><span>Generate Grad-CAM to view the spectrogram overlay for this selected window.</span></div>{/if}</section>
        {/if}
      {:else if activePage === 'incidents'}
        <section class="panel incident-panel"><div class="panel-header"><div><div class="panel-kicker">AUDITABLE DETECTION RECORDS</div><h2>Incident register</h2></div><button class="outline-button" on:click={exportCsv}><Download size={15}/> EXPORT CSV</button></div><div class="filter-bar"><div class="search-field"><Search size={15}/><input placeholder="Search clip, zone or class..." bind:value={searchText}/></div><select bind:value={filterStatus}><option value="All">All statuses</option><option>ALERT</option><option>Uncertain</option><option>Clear</option></select><select bind:value={filterZone}><option value="All">All zones</option>{#each zones as z}<option value={z.name}>{z.name}</option>{/each}</select><select bind:value={filterClass}><option value="All">All classes</option>{#each ['Logging_Threat','Fire','Normal_Forest'] as c}<option value={c}>{c.replace('_',' ')}</option>{/each}</select></div><div class="table-wrap"><table><thead><tr><th>EVENT / TIME</th><th>SENSOR ZONE</th><th>CLASSIFICATION</th><th>CONFIDENCE</th><th>INFERENCE</th><th>STATUS</th></tr></thead><tbody>{#each filteredIncidents as item}<tr><td><strong>{item.clip}</strong><small>{new Date(item.timestamp).toLocaleString()} · {item.window_label}</small></td><td>{item.zone}</td><td><span class="class-label">{item.class_name.replace('_',' ')}</span></td><td><div class="table-confidence"><span>{item.confidence.toFixed(1)}%</span><i><b style={`width:${item.confidence}%`}></b></i></div></td><td>{item.inference_ms.toFixed(1)} ms</td><td><span class:status-alert={item.status === 'ALERT'} class:status-review={item.status === 'Uncertain'} class:status-clear={item.status === 'Clear'} class="status-tag">{item.status}</span></td></tr>{:else}<tr><td colspan="6"><div class="table-empty">No records match the selected filters.</div></td></tr>{/each}</tbody></table></div><div class="table-footer"><span>SHOWING {filteredIncidents.length} OF {incidents.length} RECORDS</span><span>LOCAL DATABASE · SQLITE</span></div></section>
      {:else if activePage === 'model'}
        <section class="metrics-grid model-metrics"><div class="metric-card"><div class="metric-top"><span>TEST MACRO F1</span><div class="metric-icon green"><Gauge size={17}/></div></div><div class="metric-value">{((health?.metrics?.test_macro_f1 || 0) * 100).toFixed(2)}<small>%</small></div><div class="metric-foot">Held-out test set</div></div><div class="metric-card"><div class="metric-top"><span>BEST VALIDATION F1</span><div class="metric-icon blue"><Activity size={17}/></div></div><div class="metric-value">{((health?.metrics?.best_val_macro_f1 || 0) * 100).toFixed(2)}<small>%</small></div><div class="metric-foot">Best validation checkpoint</div></div><div class="metric-card"><div class="metric-top"><span>CPU INFERENCE</span><div class="metric-icon yellow"><Zap size={17}/></div></div><div class="metric-value">{health?.metrics?.cpu_inference_ms || '—'}<small> ms</small></div><div class="metric-foot">Recorded during evaluation</div></div><div class="metric-card"><div class="metric-top"><span>CHECKPOINT SIZE</span><div class="metric-icon orange"><Cpu size={17}/></div></div><div class="metric-value">{health?.model_size_mb || 0}<small> MB</small></div><div class="metric-foot">resnet18_forest.pth</div></div></section>
        <section class="model-grid"><div class="panel model-detail"><div class="panel-header"><div><div class="panel-kicker">ACTIVE CLASSIFIER</div><h2>Model configuration</h2></div><span class="panel-chip"><span class="live-dot"></span> LOADED</span></div><div class="model-name"><div class="model-emblem"><Cpu size={25}/></div><div><strong>ResNet-18</strong><small>Forest acoustic threat classifier</small></div></div><div class="spec-list"><div><span>Architecture</span><b>Residual CNN · 18 layers</b></div><div><span>Input representation</span><b>Log-Mel spectrogram</b></div><div><span>Input dimensions</span><b>3 × 224 × 224</b></div><div><span>Sample rate</span><b>22,050 Hz</b></div><div><span>Window duration</span><b>5.0 seconds</b></div><div><span>Confidence gate</span><b>{Math.round(threshold * 100)}%</b></div><div><span>Runtime device</span><b>{health?.device || '—'}</b></div><div><span>Explainability</span><b>Grad-CAM · layer4</b></div></div><div class="class-catalog"><span>OUTPUT CLASSES</span><div><i class="legend-dot logging"></i> Logging_Threat</div><div><i class="legend-dot fire"></i> Fire</div><div><i class="legend-dot normal"></i> Normal_Forest</div></div></div><div class="panel evaluation-panel"><div class="panel-header"><div><div class="panel-kicker">TRAINING & VALIDATION ARTIFACTS</div><h2>Evaluation evidence</h2></div><span class="panel-chip">REPORTS DIRECTORY</span></div><div class="artifact"><div class="artifact-thumb"><img src={`${API}/reports/confusion_matrix.png`} alt="Confusion matrix"/></div><div><strong>Confusion matrix</strong><small>Held-out test classification performance</small><a href={`${API}/reports/confusion_matrix.png`} target="_blank">OPEN FULL IMAGE ↗</a></div></div><div class="artifact"><div class="artifact-thumb"><img src={`${API}/reports/training_curves.png`} alt="Training curves"/></div><div><strong>Training curves</strong><small>Training loss and validation Macro-F1</small><a href={`${API}/reports/training_curves.png`} target="_blank">OPEN FULL IMAGE ↗</a></div></div><div class="artifact"><div class="artifact-thumb"><img src={`${API}/reports/failure_case_gradcam.png`} alt="Failure case Grad-CAM"/></div><div><strong>Failure case · Grad-CAM</strong><small>Example of a model misclassification</small><a href={`${API}/reports/failure_case_gradcam.png`} target="_blank">OPEN FULL IMAGE ↗</a></div></div><div class="evaluation-note"><Shield size={15}/> Model outputs are decision-support signals. Grad-CAM highlights influential regions but does not prove a threat is present.</div></div></section>
      {/if}
      <footer class="page-footer"><span>FORESTWATCH ACOUSTIC INTELLIGENCE PLATFORM</span><span>RESNET-18 <i></i> GRAD-CAM <i></i> FASTAPI</span></footer>
    </div>
  </main>
</div>


<style>
  :global(*){box-sizing:border-box} :global(html){background:#090e13;color:#e5eaef;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-size:13px} :global(body){margin:0;min-width:320px;background:#090e13} :global(button),:global(input),:global(select){font:inherit} :global(button){cursor:pointer}
  .app-shell{min-height:100vh;background:radial-gradient(ellipse at 78% -20%,rgba(35,91,62,.17),transparent 38%),#090e13}.sidebar{position:fixed;z-index:20;inset:0 auto 0 0;width:244px;background:#0c1116;border-right:1px solid #23282d;display:flex;flex-direction:column;padding:25px 16px 16px}.brand{display:flex;align-items:center;gap:11px;padding:0 7px 32px}.brand-mark{width:38px;height:38px;border-radius:11px;background:linear-gradient(145deg,#41464b,#272c31);display:grid;place-items:center;color:#cdd2d7;border:1px solid #555a5f}.brand strong{font-size:14px;letter-spacing:.12em;color:#e8edf2;display:block}.brand strong span{color:#979ca1}.brand small{font-size:11px;letter-spacing:.18em;color:#797e83;display:block;margin-top:4px}.mobile-close,.menu-btn{display:none}.station-label,.panel-kicker,.eyebrow,.meta-label{font-size:12px;letter-spacing:.16em;font-weight:800;color:#71767b}.station-label{padding:0 10px 12px}.sidebar nav{display:grid;gap:5px}.sidebar nav button{display:flex;align-items:center;gap:12px;padding:12px 11px;border:1px solid transparent;border-radius:7px;background:transparent;color:#898e93;text-align:left;font-size:11px;font-weight:600;transition:.18s}.sidebar nav button:hover{background:#161b20;color:#dce1e6}.sidebar nav button.active{background:linear-gradient(90deg,rgba(49,111,72,.25),rgba(28,65,43,.13));border-color:#363b40;color:#d3d8dd}.sidebar nav button.active:before{content:"";position:absolute;left:0;width:3px;height:28px;background:#6bb782;border-radius:0 4px 4px 0}.nav-key{margin-left:auto;font-size:12px;color:#5d6267;font-variant-numeric:tabular-nums}.nav-count{font-style:normal;font-size:12px;background:#512b20;color:#ffb18d;border-radius:10px;padding:2px 6px}.sidebar-spacer{flex:1}.station-card{border:1px solid #2a2f34;background:linear-gradient(145deg,#181d22,#0f1419);border-radius:9px;padding:13px 12px;margin:12px 2px}.station-card-top{font-size:11px;letter-spacing:.15em;color:#83888d;display:flex;align-items:center;gap:7px}.live-dot{width:7px;height:7px;border-radius:50%;display:inline-block;background:#65c68a;box-shadow:0 0 0 3px rgba(101,198,138,.11)}.live-dot.offline{background:#dc806b;box-shadow:0 0 0 3px rgba(220,128,107,.1)}.station-card>strong{display:block;font-size:12px;letter-spacing:.08em;margin:10px 0 3px;color:#ced3d8}.station-card>small{display:block;color:#797e83;font-size:12px;margin-bottom:13px}.station-line{display:flex;justify-content:space-between;border-top:1px solid #252a2f;padding:8px 0 0;margin-top:7px;font-size:11px;letter-spacing:.1em;color:#71767b}.station-line b{color:#b4b9be;font-size:11px}.sidebar-footer{display:flex;justify-content:space-between;padding:12px 4px 0;color:#51565b;font-size:10px;letter-spacing:.1em}.main-area{margin-left:244px;min-height:100vh}.topbar{height:62px;border-bottom:1px solid #21262b;display:flex;align-items:center;justify-content:space-between;padding:0 34px;background:rgba(8,20,14,.84)}.breadcrumb{font-size:12px;letter-spacing:.12em;color:#6b7075}.breadcrumb span{padding:0 9px;color:#4b5055}.breadcrumb b{color:#bbc0c5;font-size:12px}.topbar-right,.topbar-left{display:flex;align-items:center;gap:17px}.connection{font-size:12px;letter-spacing:.08em;color:#9a9fa4;display:flex;align-items:center;gap:8px}.topbar-divider{height:22px;width:1px;background:#2b3035}.station-id{display:grid;gap:2px}.station-id span{font-size:10px;color:#696e73;letter-spacing:.12em}.station-id b{font-size:13px;color:#cbd0d5;letter-spacing:.12em}.icon-button{width:31px;height:31px;border:1px solid #33383d;border-radius:6px;background:#151a1f;color:#a5aaaf;display:grid;place-items:center}.content-wrap{max-width:1600px;margin:0 auto;padding:30px 34px 20px}.page-heading{display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:25px}.eyebrow{display:flex;align-items:center;gap:8px;color:#8f9499;font-size:11px}.eyebrow-line{width:17px;height:1px;background:#6bb582}.page-heading h1{font-size:26px;letter-spacing:-.045em;font-weight:650;margin:8px 0 4px;color:#e5eaef}.page-heading p{font-size:11px;color:#82878c;margin:0}.heading-meta{text-align:right;border-right:2px solid #4e9b68;padding-right:13px}.meta-label{font-size:11px}.meta-value{font-size:24px;line-height:1.2;font-weight:650;color:#cfd4d9}.meta-value small{font-size:12px}.meta-note{font-size:10px;color:#73787d;letter-spacing:.12em;margin-top:3px}.metrics-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:14px}.metric-card,.panel{background:linear-gradient(145deg,rgba(16,32,23,.98),rgba(11,25,17,.98));border:1px solid #262b30;border-radius:9px;box-shadow:0 8px 25px rgba(0,0,0,.08)}.metric-card{padding:15px 16px 13px;min-height:112px}.metric-top{display:flex;align-items:center;justify-content:space-between}.metric-top>span{font-size:11px;color:#83888d;letter-spacing:.13em;font-weight:700}.metric-icon{width:29px;height:29px;border-radius:7px;display:grid;place-items:center}.metric-icon.green{background:rgba(78,162,104,.12);color:#77c18d}.metric-icon.orange{background:rgba(223,133,76,.12);color:#e7a36a}.metric-icon.blue{background:rgba(91,151,194,.12);color:#85b8dc}.metric-icon.yellow{background:rgba(205,171,85,.12);color:#d7bd75}.metric-value{font-size:26px;font-weight:650;letter-spacing:-.04em;color:#e6ebf0;margin:7px 0 4px;font-variant-numeric:tabular-nums}.metric-value small{font-size:12px;color:#9a9fa4;font-weight:500}.metric-foot{display:flex;align-items:center;gap:7px;color:#797e83;font-size:12px}.metric-mark{width:5px;height:5px;border-radius:50%}.green-mark{background:#70bd86}.orange-mark{background:#e79b61}.blue-mark{background:#80b4d6}.yellow-mark{background:#d9bd72}.overview-grid{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(260px,.9fr);gap:13px;margin-bottom:13px}.panel{padding:17px}.panel-header{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.panel-header h2{font-size:14px;letter-spacing:-.025em;margin:5px 0 0;color:#dee3e8;font-weight:600}.panel-kicker{font-size:11px}.panel-chip{display:inline-flex;align-items:center;gap:6px;border:1px solid #353a3f;border-radius:4px;padding:5px 7px;color:#8d9297;font-size:10px;letter-spacing:.11em;white-space:nowrap}.panel-chip .live-dot{width:5px;height:5px}.subtle-icon{color:#72777c}.chart{width:100%}.activity-chart{height:220px;margin-top:7px}.panel-foot{display:flex;justify-content:space-between;color:#6b7075;font-size:11px;border-top:1px solid #23282d;padding-top:9px;letter-spacing:.04em}.donut-wrap{height:160px;position:relative}.donut-chart{height:160px}.donut-center{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none}.donut-center strong{font-size:24px;color:#e4e9ee;font-weight:650}.donut-center small{font-size:10px;letter-spacing:.16em;color:#7c8186}.legend-list{display:grid;gap:9px;padding:2px 5px 0}.legend-list>div{display:flex;align-items:center;gap:8px;color:#8a8f94;font-size:12px}.legend-list b{margin-left:auto;color:#cbd0d5;font-variant-numeric:tabular-nums}.legend-dot{width:7px;height:7px;border-radius:50%;display:inline-block;flex:none}.logging{background:#e5a34d}.fire{background:#ed725b}.normal{background:#5db58a}.lower-grid{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(280px,1fr);gap:13px}.map-panel{position:relative;min-height:350px;overflow:hidden}.map-view{height:225px;margin:13px -17px 0;background:#11161b}.map-view :global(.maplibregl-canvas){outline:none}.map-view :global(.maplibregl-ctrl-attrib){font-size:11px;background:rgba(7,17,13,.75);color:#82878c}.map-view :global(.maplibregl-ctrl-attrib a){color:#a0a5aa}.map-node{width:18px;height:18px;border-radius:50%;background:rgba(83,185,119,.2);border:1px solid #6ac18b;display:grid;place-items:center;box-shadow:0 0 0 5px rgba(83,185,119,.1)}.map-node span{width:6px;height:6px;border-radius:50%;background:#7bd296}.map-empty{position:absolute;top:110px;left:0;right:0;display:flex;align-items:center;flex-direction:column;gap:7px;color:#93989d;pointer-events:none}.map-empty svg{color:#82878c}.map-empty span{font-size:13px;font-weight:600}.map-empty small{font-size:11px;color:#71767b}.map-controls{display:flex;align-items:flex-end;gap:10px;margin-top:12px}.zone-select-wrap{display:grid;gap:5px;min-width:160px}.zone-select-wrap label,.form-row label{font-size:11px;letter-spacing:.1em;color:#7b8085}.zone-select-wrap select,.form-row select,.filter-bar select{height:31px;border:1px solid #33383d;border-radius:5px;background:#0f1419;color:#c3c8cd;padding:0 8px;font-size:12px;min-width:0}.coordinate-fields{display:flex;gap:5px;flex:1}.coordinate-fields input{min-width:0;width:30%;height:31px;border:1px solid #33383d;border-radius:5px;background:#0f1419;color:#c3c8cd;padding:0 7px;font-size:12px}.small-action{display:inline-flex;align-items:center;justify-content:center;gap:5px;border:1px solid #41464b;border-radius:5px;background:#1d2227;color:#b1b6bb;padding:7px 9px;font-size:11px;font-weight:700;letter-spacing:.07em;white-space:nowrap}.small-action:hover{background:#292e33}.map-disclaimer{font-size:11px;color:#696e73;margin-top:9px}.recent-panel{min-height:350px}.text-action{border:0;background:none;color:#a4a9ae;font-size:11px;letter-spacing:.1em;font-weight:700}.text-action span{font-size:12px;margin-left:4px}.recent-list{margin-top:11px}.recent-item{display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid #23282d}.event-symbol{width:29px;height:29px;border-radius:7px;background:#1d2227;color:#979ca1;display:grid;place-items:center}.event-symbol.alert-symbol{background:rgba(190,92,55,.13);color:#e58c65}.event-symbol.review-symbol{background:rgba(197,159,73,.12);color:#d8b96c}.event-main{display:grid;gap:4px;min-width:0}.event-main strong{font-size:13px;color:#cfd4d9;font-weight:600}.event-main small{font-size:11px;color:#797e83;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:190px}.event-side{margin-left:auto;display:grid;justify-items:end;gap:4px}.event-side>span{font-size:10px;letter-spacing:.08em;font-weight:800}.event-side small{font-size:11px;color:#8b9095}.status-alert{color:#f09872!important}.status-review{color:#e2c16e!important}.status-clear{color:#78c493!important}.empty-state,.table-empty{display:flex;align-items:center;justify-content:center;flex-direction:column;gap:9px;min-height:230px;color:#787d82;text-align:center}.empty-state strong{font-size:12px;color:#b2b7bc}.empty-state span{font-size:12px}.command-strip{margin-top:13px;border:1px solid #383d42;border-radius:8px;background:linear-gradient(90deg,rgba(34,84,49,.28),rgba(17,40,25,.65));padding:14px 16px;display:flex;align-items:center;gap:13px}.strip-icon{width:36px;height:36px;border-radius:8px;background:#2a2f34;color:#8dcea0;display:grid;place-items:center}.command-strip>div:nth-child(2){display:grid;gap:4px}.command-strip strong{font-size:13px;color:#cfd4d9}.command-strip span{font-size:12px;color:#84898e}.command-strip .primary-button{margin-left:auto}.primary-button{height:34px;border:1px solid #3e8855;border-radius:5px;background:linear-gradient(135deg,#44494e,#33383d);color:#e5eaef;display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:0 13px;font-size:11px;letter-spacing:.1em;font-weight:800;white-space:nowrap}.primary-button:hover:not(:disabled){filter:brightness(1.12)}.primary-button:disabled{opacity:.45;cursor:not-allowed}.primary-button.compact{height:29px;margin-top:6px}.notice{display:flex;align-items:center;gap:9px;border-radius:6px;padding:10px 12px;margin-bottom:14px;font-size:13px}.notice button{margin-left:auto;border:0;background:none;color:inherit}.error-notice{background:rgba(147,56,46,.18);border:1px solid #67362f;color:#f1a18e}.success-notice{background:rgba(49,122,72,.15);border:1px solid #4b5055;color:#b5babf}.loading-state{height:55vh;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:14px;color:#7f8489;font-size:12px;letter-spacing:.18em}.loader,.button-spinner{width:19px;height:19px;border:2px solid #34393e;border-top-color:#79c48e;border-radius:50%;animation:spin .8s linear infinite}@keyframes spin{to{transform:rotate(360deg)}}.analysis-layout{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(300px,.85fr);gap:13px}.ingest-panel,.pipeline-panel{min-height:360px}.drop-zone{margin-top:15px;min-height:160px;border:1px dashed #44494e;border-radius:7px;background:rgba(22,48,30,.25);display:flex;align-items:center;justify-content:center;flex-direction:column;gap:8px;cursor:pointer;transition:.2s}.drop-zone:hover{border-color:#8b9095;background:rgba(32,75,45,.22)}.drop-zone input{display:none}.upload-symbol{width:38px;height:38px;border-radius:10px;background:#272c31;color:#a5aaaf;display:grid;place-items:center}.drop-zone strong{font-size:11px;color:#d5dadf}.drop-zone span{font-size:12px;color:#868b90}.drop-zone small{font-size:10px;color:#60656a;letter-spacing:.16em}.test-library{display:flex;gap:7px;margin-top:10px}.test-library select{min-width:0;flex:1;height:30px;border:1px solid #33383d;border-radius:5px;background:#0f1419;color:#c3c8cd;padding:0 8px;font-size:12px}.mic-actions{display:flex;align-items:center;gap:9px;margin-top:10px}.record-button{height:29px;border:1px solid #40454a;border-radius:5px;background:#191e23;color:#b3b8bd;display:inline-flex;align-items:center;gap:7px;padding:0 10px;font-size:11px;font-weight:800;letter-spacing:.07em}.record-button.stop{border-color:#754437;background:#321e18;color:#f0a38b}.record-button.stop>span{width:7px;height:7px;background:#ec886e;border-radius:2px}.recording-indicator{display:flex;align-items:center;gap:6px;color:#ef987d;font-size:11px;letter-spacing:.08em}.recording-indicator i{width:6px;height:6px;border-radius:50%;background:#ec8069;box-shadow:0 0 0 4px rgba(236,128,105,.12)}.audio-player{width:100%;height:34px;margin-top:9px;filter:sepia(20%) saturate(65%)}.form-row{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:17px}.form-row label{display:grid;gap:7px}.form-row label strong{font-size:13px;color:#c4c9ce}.form-row select{width:100%;height:34px}.threshold-slider{width:100%;accent-color:#6ab781}.threshold-note{display:flex;align-items:center;gap:7px;color:#7b8085;font-size:11px;margin-top:12px}.analyze-button{width:100%;height:39px;margin-top:16px}.button-spinner{width:13px;height:13px;border-width:1.5px}.pipeline{margin-top:22px}.pipeline-step{display:flex;align-items:center;gap:11px}.pipeline-icon{width:32px;height:32px;border-radius:7px;background:#1f2429;border:1px solid #363b40;color:#a3a8ad;display:grid;place-items:center}.pipeline-step>div:nth-child(2){display:grid;gap:4px}.pipeline-step strong{font-size:13px;color:#ccd1d6}.pipeline-step small{font-size:11px;color:#7a7f84}.step-state{margin-left:auto;color:#60656a;font-size:12px;letter-spacing:.1em}.pipeline-connector{height:15px;border-left:1px dashed #44494e;margin:2px 0 2px 16px}.pipeline-foot{border-top:1px solid #252a2f;margin-top:16px;padding-top:12px;display:flex;align-items:center;gap:8px;color:#81868b;font-size:11px}.results-panel,.xai-panel,.incident-panel{margin-top:13px}.result-summary{display:grid;grid-template-columns:repeat(4,1fr);background:#0e1318;border:1px solid #252a2f;border-radius:6px;margin-top:14px;padding:12px}.result-summary>div{display:grid;gap:6px;padding:0 12px;border-right:1px solid #282d32}.result-summary>div:first-child{padding-left:4px}.result-summary>div:last-child{border:0}.result-summary small{font-size:10px;color:#787d82;letter-spacing:.12em}.result-summary strong{font-size:16px;color:#d9dee3}.text-orange{color:#ef9b70!important}.window-list{margin-top:10px}.window-row{width:100%;display:flex;align-items:center;gap:13px;border:1px solid transparent;border-bottom-color:#252a2f;background:transparent;color:#a1a6ab;padding:11px 9px;text-align:left}.window-row:hover,.window-row.selected-window{background:#1a1f24;border-color:#393e43;border-radius:5px}.window-index{font-size:12px;color:#6b7075}.window-name{display:grid;gap:4px;min-width:110px}.window-name strong{font-size:13px;color:#cdd2d7}.window-name small{font-size:11px;color:#7b8085}.window-confidence{margin-left:auto;display:grid;gap:5px;width:100px}.window-confidence b{font-size:12px;color:#cacfd4}.confidence-track,.table-confidence i{height:3px;background:#2b3035;border-radius:4px;overflow:hidden}.confidence-track i,.table-confidence b{display:block;height:100%;background:#6dbb83;border-radius:4px}.window-row>.status-tag{margin-left:8px}.window-row>svg{color:#686d72}.status-tag{font-size:10px;font-weight:800;letter-spacing:.08em;padding:4px 6px;border-radius:4px;background:#1b2025;color:#81c397;white-space:nowrap}.status-tag.status-alert{background:rgba(171,77,47,.14);color:#ef9a72!important}.status-tag.status-review{background:rgba(184,149,55,.13);color:#e2c16e!important}.status-tag.status-clear{background:rgba(61,137,84,.13);color:#80c596!important}.xai-intro{display:flex;align-items:center;justify-content:space-between;margin:14px 0;padding:12px;border:1px solid #2b3035;background:#0f1419;border-radius:6px}.xai-intro>div{display:grid;gap:5px}.xai-intro strong{font-size:11px;color:#d3d8dd}.xai-intro span{font-size:11px;color:#82878c}.outline-button{height:31px;display:inline-flex;align-items:center;justify-content:center;gap:7px;padding:0 10px;border:1px solid #44494e;border-radius:5px;background:#191e23;color:#b9bec3;font-size:11px;font-weight:800;letter-spacing:.08em}.outline-button:disabled{opacity:.5;cursor:wait}.xai-placeholder{min-height:190px;display:flex;align-items:center;justify-content:center;flex-direction:column;gap:9px;color:#797e83}.xai-placeholder-icon{width:43px;height:43px;border-radius:50%;display:grid;place-items:center;background:#1f2429;color:#999ea3}.xai-placeholder strong{font-size:11px;color:#b3b8bd}.xai-placeholder span{font-size:12px}.xai-image-wrap{background:#f4f4f4;border-radius:6px;padding:8px;overflow:hidden}.xai-image-wrap img{width:100%;height:auto;display:block}.xai-actions{display:flex;align-items:center;gap:8px;margin-top:10px}.xai-actions>span{display:flex;align-items:center;gap:6px;color:#989da2;font-size:11px;margin-right:auto}.incident-panel{min-height:400px}.filter-bar{display:flex;gap:8px;margin:15px 0 11px}.search-field{height:32px;display:flex;align-items:center;gap:7px;flex:1;border:1px solid #33383d;border-radius:5px;background:#0f1419;color:#797e83;padding:0 9px}.search-field input{border:0;outline:0;background:none;color:#cbd0d5;width:100%;font-size:12px}.filter-bar select{height:32px;min-width:125px}.table-wrap{overflow-x:auto}table{width:100%;border-collapse:collapse;min-width:750px}thead{background:#0e1318}th{text-align:left;font-size:10px;color:#797e83;letter-spacing:.13em;font-weight:800;padding:11px 10px;border-top:1px solid #292e33;border-bottom:1px solid #292e33}td{padding:12px 10px;border-bottom:1px solid #22272c;color:#a5aaaf;font-size:12px}td:first-child{display:grid;gap:5px}td:first-child strong{font-size:12px;color:#ccd1d6;font-weight:600}td:first-child small{font-size:11px;color:#73787d}.class-label{color:#bfc4c9}.table-confidence{display:flex;align-items:center;gap:8px}.table-confidence span{width:37px;color:#c6cbd0}.table-confidence i{width:55px}.table-confidence b{background:#6dbb83}.table-footer{display:flex;justify-content:space-between;color:#6b7075;font-size:10px;letter-spacing:.12em;padding-top:12px}.model-metrics{margin-bottom:13px}.model-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:13px}.model-name{display:flex;align-items:center;gap:12px;margin:20px 0}.model-emblem{width:46px;height:46px;border:1px solid #41464b;background:#252a2f;border-radius:9px;display:grid;place-items:center;color:#a9aeb3}.model-name>div:last-child{display:grid;gap:5px}.model-name strong{font-size:15px;color:#d9dee3}.model-name small{font-size:12px;color:#82878c}.spec-list{border-top:1px solid #282d32}.spec-list>div{display:flex;justify-content:space-between;padding:10px 3px;border-bottom:1px solid #23282d;font-size:12px}.spec-list span{color:#81868b}.spec-list b{color:#bfc4c9;font-weight:600}.class-catalog{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:15px}.class-catalog>span{grid-column:1/-1;color:#72777c;font-size:10px;letter-spacing:.13em}.class-catalog>div{display:flex;align-items:center;gap:6px;padding:8px 7px;border:1px solid #2b3035;border-radius:5px;background:#11161b;color:#a3a8ad;font-size:11px}.artifact{display:flex;align-items:center;gap:12px;padding:13px 0;border-bottom:1px solid #24292e}.artifact-thumb{width:82px;height:57px;background:#f5f5f5;border-radius:4px;overflow:hidden;flex:none}.artifact-thumb img{width:100%;height:100%;object-fit:contain}.artifact>div:last-child{display:grid;gap:5px}.artifact strong{font-size:13px;color:#ccd1d6}.artifact small{font-size:11px;color:#7f8489}.artifact a{font-size:10px;color:#a7acb1;letter-spacing:.1em;text-decoration:none}.evaluation-note{display:flex;gap:8px;align-items:flex-start;margin-top:14px;padding:10px;border-radius:5px;background:#191e23;color:#94999e;font-size:11px;line-height:1.6}.evaluation-note svg{flex:none;color:#afb4b9}.page-footer{display:flex;justify-content:space-between;padding:20px 2px 5px;color:#53585d;font-size:10px;letter-spacing:.13em}.page-footer i{display:inline-block;width:3px;height:3px;background:#63686d;border-radius:50%;vertical-align:middle;margin:0 5px}
  @media(max-width:1100px){.sidebar{width:215px}.main-area{margin-left:215px}.content-wrap{padding:25px 22px}.topbar{padding:0 22px}.metrics-grid{grid-template-columns:repeat(2,1fr)}.lower-grid,.overview-grid{grid-template-columns:1fr}.map-panel{min-height:340px}.recent-panel{min-height:auto}.model-grid{grid-template-columns:1fr}}
  @media(max-width:760px){.sidebar{transform:translateX(-100%);transition:transform .22s ease;width:255px;box-shadow:15px 0 45px #0008}.sidebar.mobile-open{transform:translateX(0)}.mobile-close{display:grid;place-items:center;margin-left:auto;border:0;background:none;color:#999ea3}.main-area{margin-left:0}.menu-btn{display:grid;place-items:center;border:1px solid #33383d;border-radius:5px;background:#151a1f;color:#a5aaaf;width:30px;height:30px}.topbar{height:56px;padding:0 14px}.topbar-left{gap:10px}.breadcrumb{font-size:11px}.topbar-right{gap:9px}.connection{font-size:0}.connection .live-dot{width:8px;height:8px}.station-id{display:none}.content-wrap{padding:22px 14px}.page-heading{align-items:flex-start}.page-heading h1{font-size:22px}.heading-meta{display:none}.metrics-grid{gap:8px}.metric-card{padding:12px;min-height:103px}.metric-value{font-size:23px}.metric-top>span{font-size:10px}.overview-grid,.lower-grid,.analysis-layout{grid-template-columns:1fr}.panel{padding:13px}.activity-chart{height:200px}.map-controls{align-items:stretch;flex-direction:column}.coordinate-fields input{flex:1;width:25%}.command-strip{align-items:flex-start;flex-wrap:wrap}.command-strip>div:nth-child(2){flex:1;min-width:190px}.command-strip .primary-button{margin-left:49px}.form-row{grid-template-columns:1fr}.result-summary{grid-template-columns:repeat(2,1fr);gap:12px}.result-summary>div:nth-child(2){border:0}.result-summary>div:nth-child(3){padding-left:4px}.window-row{gap:7px;padding:10px 4px}.window-confidence{width:65px}.window-name{min-width:85px}.window-row>.status-tag{font-size:6px}.xai-intro{align-items:flex-start;gap:10px;flex-direction:column}.xai-actions{flex-wrap:wrap}.xai-actions>span{width:100%}.filter-bar{flex-wrap:wrap}.search-field{flex-basis:100%}.filter-bar select{flex:1;min-width:0}.page-footer{gap:10px;flex-direction:column}.panel-header h2{font-size:13px}}

  /* Full-screen geospatial command layout */
  html, body { min-height:100%; overflow:hidden; }
  .app-shell.map-command-layout { position:relative; display:block; width:100%; height:100vh; min-height:620px; overflow:hidden; background:#0a0f14; }
  .map-stage { position:absolute; inset:0; z-index:0; width:100%; height:100%; min-height:0; border:0; border-radius:0; filter:brightness(.58) saturate(.72) sepia(.12) hue-rotate(58deg); }
  .map-stage .maplibregl-canvas { outline:none; }
  .map-hud { position:absolute; z-index:3; top:82px; left:274px; display:grid; gap:5px; padding:13px 16px; min-width:230px; background:rgba(8,20,14,.88); border:1px solid rgba(113,155,119,.25); border-radius:8px; box-shadow:0 10px 35px #0005; backdrop-filter:blur(12px); pointer-events:none; }
  .map-hud .hud-kicker { color:#999ea3; font-size:11px; letter-spacing:.17em; }
  .map-hud strong { color:#e3e8ed; font-size:12px; letter-spacing:.1em; }
  .map-hud small { color:#8c9196; font-size:11px; letter-spacing:.1em; }
  .map-empty-overlay { position:absolute; z-index:2; left:50%; top:50%; transform:translate(-50%,-50%); display:grid; justify-items:center; gap:8px; padding:20px 24px; border:1px solid rgba(113,155,119,.25); border-radius:9px; background:rgba(8,20,14,.82); color:#b4b9be; text-align:center; backdrop-filter:blur(10px); pointer-events:none; }
  .map-empty-overlay strong { font-size:12px; letter-spacing:.13em; }.map-empty-overlay span { font-size:12px; color:#898e93; }
  .map-legend { position:absolute; z-index:3; bottom:22px; left:274px; display:flex; align-items:center; gap:16px; flex-wrap:wrap; padding:11px 14px; border:1px solid rgba(113,155,119,.22); border-radius:7px; background:rgba(8,20,14,.88); color:#bec3c8; font-size:11px; letter-spacing:.1em; backdrop-filter:blur(12px); pointer-events:none; }
  .map-legend span { display:flex; align-items:center; gap:7px; }
  .map-legend small { color:#81868b; letter-spacing:0; }
  .legend-node { display:inline-block; width:8px; height:8px; border-radius:50%; box-shadow:0 0 0 4px #ffffff13; }
  .normal-node { background:#83d69b; }.alert-node { background:#f17e5f; }
  .sidebar { position:absolute; z-index:8; left:14px; top:14px; bottom:14px; width:238px; border:1px solid rgba(113,155,119,.23); border-radius:10px; background:rgba(7,19,13,.94); box-shadow:0 16px 50px #0007; backdrop-filter:blur(16px); }
  .main-area { position:absolute; z-index:4; inset:0; margin:0; min-width:0; pointer-events:none; }
  .topbar { position:absolute; top:14px; left:266px; right:14px; height:52px; padding:0 17px; border:1px solid rgba(113,155,119,.22); border-radius:9px; background:rgba(7,19,13,.88); box-shadow:0 10px 35px #0005; backdrop-filter:blur(14px); pointer-events:auto; }
  .content-wrap { position:absolute; top:78px; right:14px; bottom:14px; width:min(480px, calc(100vw - 292px)); overflow:auto; padding:19px; border:1px solid rgba(113,155,119,.23); border-radius:10px; background:rgba(7,18,13,.94); box-shadow:0 16px 50px #0007; backdrop-filter:blur(16px); pointer-events:auto; scrollbar-width:thin; scrollbar-color:#40454a transparent; }
  .page-heading { margin-bottom:17px; }.page-heading h1 { font-size:23px; }.page-heading p { max-width:350px; }
  .heading-meta { min-width:76px; }.metrics-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }.metric-card { min-height:100px; padding:12px; }.metric-value { font-size:24px; }
  .overview-grid,.lower-grid,.analysis-layout,.model-grid { grid-template-columns:1fr; gap:10px; }
  .activity-chart { height:190px; }.donut-chart { height:150px; }.distribution-panel { display:grid; grid-template-columns:1fr 1fr; align-items:center; }.distribution-panel .panel-header { grid-column:1/-1; }.distribution-panel .donut-wrap { min-width:0; }.distribution-panel .legend-list { padding-left:8px; }
  .map-location-card { position:absolute; z-index:3; left:274px; bottom:78px; width:245px; display:grid; gap:9px; padding:13px; border:1px solid rgba(113,155,119,.25); border-radius:8px; background:rgba(8,20,14,.91); box-shadow:0 10px 35px #0005; backdrop-filter:blur(12px); }
  .map-card-title { display:flex; align-items:center; gap:7px; color:#c3c8cd; font-size:11px; font-weight:800; letter-spacing:.12em; }
  .map-location-card label { display:grid; gap:5px; color:#81868b; font-size:11px; letter-spacing:.1em; }
  .map-location-card select,.map-location-card input { min-width:0; width:100%; height:30px; border:1px solid #33383d; border-radius:5px; background:#0f1419; color:#cbd0d5; padding:0 8px; font-size:12px; }
  .map-location-card .coordinate-fields { display:grid; grid-template-columns:1fr 1fr; gap:6px; }
  .map-location-card .small-action { height:29px; border:1px solid #44494e; border-radius:5px; background:#191e23; color:#b9bec3; font-size:11px; font-weight:800; letter-spacing:.08em; }
  .recent-panel { min-height:0; }.command-strip { margin-top:10px; }.page-footer { padding-bottom:0; }
  .map-node { width:17px; height:17px; border-radius:50%; border:2px solid #e9eef3; background:#68bd7c; box-shadow:0 0 0 6px #64d28230,0 0 20px #64d282a8; }
  .map-node span { display:block; width:5px; height:5px; margin:4px auto; border-radius:50%; background:#f2f7fc; }
  @media(max-width:1100px) { .sidebar { width:215px; }.map-hud,.map-legend,.map-location-card { left:244px; }.content-wrap { width:min(440px,calc(100vw - 260px)); padding:15px; }.topbar { left:244px; } }
  @media(max-width:760px) { html,body { overflow:auto; }.app-shell.map-command-layout { min-height:100vh; height:auto; overflow:visible; }.map-stage { position:fixed; }.sidebar { position:fixed; left:10px; top:10px; bottom:10px; width:255px; transform:translateX(-115%); transition:transform .22s ease; }.sidebar.mobile-open { transform:translateX(0); }.main-area { position:relative; inset:auto; min-height:100vh; }.topbar { position:fixed; top:10px; left:10px; right:10px; height:50px; padding:0 10px; }.content-wrap { position:relative; top:auto; right:auto; bottom:auto; width:auto; margin:70px 10px 12px; max-height:none; padding:14px; }.map-hud { top:70px; left:10px; min-width:0; padding:9px 11px; }.map-legend { left:10px; bottom:14px; max-width:calc(100vw - 20px); }.map-location-card { position:relative; left:auto; bottom:auto; width:auto; margin:10px 0; }.overview-grid,.lower-grid,.analysis-layout { grid-template-columns:1fr; }.metrics-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }.heading-meta { display:none; }.distribution-panel { grid-template-columns:1fr 1fr; } }

  /* Command center refinement */
  :global(body){font-family:Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#e4e9ed;background:#11171c;}
  .app-shell.map-command-layout{--rail:224px;--edge:16px;background:#11171c;height:100dvh;min-height:0;}
  .map-stage{filter:none;}
  .sidebar,.topbar,.content-wrap,.map-hud,.map-location-card,.map-legend{background:rgba(18,24,30,.96);border:1px solid #35404a;box-shadow:0 8px 30px #0004;border-radius:12px;}
  .sidebar{width:var(--rail);left:16px;top:16px;bottom:16px;overflow:auto;}
  .topbar{left:256px;right:16px;top:16px;height:56px;}
  .content-wrap{top:88px;right:16px;bottom:36px;width:clamp(340px,31vw,460px);padding:18px;}
  .map-hud{top:88px;left:256px;min-width:0;}
  .map-legend{left:256px;bottom:36px;max-width:calc(100vw - 730px);gap:12px;}
  .map-location-card{display:none;left:256px;bottom:130px;width:260px;}
  .map-location-card.location-open{display:grid;}
  .location-toggle,.panel-toggle{border:1px solid #46535d;background:#202a32;color:#e1e8ed;border-radius:7px;padding:9px 12px;font-size:12px;display:flex;align-items:center;gap:8px;cursor:pointer;}
  .location-toggle{position:absolute;z-index:5;left:256px;bottom:88px;}
  .menu-btn{display:grid;place-items:center;width:34px;height:34px;border:1px solid #46535d;background:#202a32;color:#e1e8ed;border-radius:7px;}
  .nav-hidden .sidebar{display:none;}.nav-hidden .topbar,.nav-hidden .map-hud,.nav-hidden .map-legend,.nav-hidden .map-location-card,.nav-hidden .location-toggle{left:16px;}
  .panel-hidden .content-wrap{visibility:hidden;pointer-events:none;}
  .panel,.metric-card{background:#1b232a;border-color:#343e47;box-shadow:none;border-radius:9px;}
  .panel-header h2{font-size:16px;color:#e4e9ed;}.page-heading h1{font-size:24px;letter-spacing:-.035em;}.page-heading p{font-size:13px;line-height:1.5;}
  .metric-value{font-size:28px;color:#f0f4f6;}.metric-card{min-height:110px;}.metric-top>span{font-size:10px;letter-spacing:.04em;}
  .brand strong{font-size:17px;}.brand strong span{color:#8ac8a3;}.sidebar nav button{font-size:13px;min-height:43px;}.sidebar nav button.active{background:#263b35;color:#b0e4c4;}
  .panel-kicker,.eyebrow,.hud-kicker{letter-spacing:.09em;}.panel-kicker{font-size:10px;}.recent-item{padding:12px 0;}.event-main strong{font-size:13px;}.event-main small{font-size:11px;}
  .primary-button,.outline-button,.small-action{min-height:34px;}.filter-bar{flex-wrap:wrap;}.filter-bar select{flex:1;min-width:100px;}.result-summary{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}.xai-intro,.xai-actions{flex-wrap:wrap;gap:10px;}.window-row{gap:7px;}.window-name{min-width:75px;}.window-confidence{width:65px;}.class-catalog{grid-template-columns:1fr;}
  @media(max-width:1100px){.app-shell.map-command-layout{--rail:190px;}.topbar,.map-hud,.map-legend,.map-location-card,.location-toggle{left:222px;}.map-legend{max-width:calc(100vw - 590px);}.content-wrap{width:340px;}.map-hud{max-width:220px;}}
  @media(max-width:760px){.app-shell.map-command-layout{height:100dvh;overflow:hidden;}.main-area{position:absolute;inset:0;min-height:0;}.topbar,.nav-hidden .topbar{left:10px;right:10px;top:10px;}.sidebar{width:250px;}.nav-hidden .sidebar.mobile-open{display:flex;}.content-wrap{position:absolute;top:76px;right:10px;bottom:30px;left:10px;width:auto;margin:0;overflow:auto;}.map-hud,.nav-hidden .map-hud{left:10px;top:76px;}.map-legend,.nav-hidden .map-legend{left:10px;bottom:30px;max-width:calc(100vw - 20px);}.location-toggle,.nav-hidden .location-toggle{left:10px;bottom:105px;}.map-location-card,.nav-hidden .map-location-card{position:absolute;left:10px;bottom:150px;width:260px;margin:0;}.breadcrumb{display:none;}.topbar-right{gap:6px;}.panel-toggle{white-space:nowrap;}.map-empty-overlay{max-width:80vw;}.distribution-panel{display:block;}}
  .ops-panel{display:grid;gap:12px;margin-bottom:12px}.ops-panel h2{font-size:16px}.ops-panel p,.ops-panel label{font-size:13px;color:#aebbc5}.ops-panel label{display:grid;gap:6px}.ops-panel select,.ops-panel textarea{width:100%;background:#19232b;color:#e5edf2;border:1px solid #46535d;border-radius:6px;padding:9px}.ops-item{display:grid;gap:5px;text-align:left;padding:12px;background:#1c252d;border:1px solid #394650;border-radius:7px;color:#e5edf2;width:100%}.ops-item span{font-size:12px;color:#aebbc5}.ops-panel audio,.ops-panel img,.ops-item progress{width:100%}.ops-panel progress{accent-color:#d77b59}

.map-tools{position:absolute;z-index:8;bottom:85px;left:20px;display:flex;flex-direction:column;gap:8px;background:#18201fef;color:#e6efea;padding:12px;border:1px solid #48544f;border-radius:8px;font-size:12px}.map-tools input[type=number]{width:85px}.map-tools select,.map-tools button,.map-tools input{color:#e6efea;background:#27332f;border:1px solid #52635b;border-radius:4px;padding:4px}.activity-strip{display:flex;gap:3px;flex-wrap:wrap;margin:10px 0}.activity-strip span{width:8px;height:24px;border-radius:2px}

/* Responsive workspace sizing */
.app-shell.map-command-layout{--rail:248px;--rail-offset:280px;--detail-width:clamp(480px,43vw,760px)}
.sidebar{width:var(--rail);overflow:hidden;padding:20px 14px 12px;gap:0}
.brand{padding:0 4px 24px;flex-shrink:0}.brand-mark{flex:none}.brand strong{font-size:15px}.brand small{font-size:10px;letter-spacing:.1em}
.sidebar nav{gap:6px;flex-shrink:0}.sidebar nav button{min-height:44px;padding:10px;gap:10px;font-size:13px}.sidebar nav button svg{flex:none}.sidebar nav button span{flex:1}.sidebar-spacer{min-height:0}
.station-card{flex-shrink:0;margin:8px 0;padding:10px}.station-card>small{margin-bottom:6px}.station-line{padding-top:5px;margin-top:5px}.sidebar-footer{font-size:9px;gap:6px;flex-wrap:wrap}
.topbar,.map-hud,.map-legend,.map-location-card,.location-toggle{left:var(--rail-offset)}
.content-wrap{width:var(--detail-width);max-width:none;padding:20px;overflow-x:hidden;overflow-y:auto;min-width:0;scrollbar-gutter:stable}
.panel-expanded .content-wrap{width:calc(100vw - var(--rail-offset) - 16px)}
.nav-hidden.panel-expanded .content-wrap{width:calc(100vw - 32px)}
.map-legend{max-width:max(160px,calc(100vw - var(--rail-offset) - var(--detail-width) - 32px));flex-wrap:wrap}
.map-tools{left:var(--rail-offset);bottom:165px;z-index:3;max-width:220px}.nav-hidden .map-tools{left:16px}
.panel-expanded:not(.panel-hidden) .map-tools,.panel-expanded:not(.panel-hidden) .location-toggle{visibility:hidden}
.workspace-tabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:18px;padding-bottom:12px;border-bottom:1px solid #35404a}
.workspace-tabs button{display:flex;align-items:center;gap:6px;border:1px solid #394650;border-radius:6px;padding:9px 12px;background:#19232b;color:#aebbc5;font-size:12px;cursor:pointer}.workspace-tabs button.active{background:#263b35;color:#b0e4c4;border-color:#557967}
.content-wrap .panel,.content-wrap .metric-card,.content-wrap .ops-item,.content-wrap .page-heading>div{min-width:0;overflow-wrap:anywhere}.content-wrap .panel-header{flex-wrap:wrap}.content-wrap .panel-chip{white-space:normal;max-width:100%;overflow-wrap:anywhere}.content-wrap select,.content-wrap input,.content-wrap textarea,.content-wrap audio,.content-wrap img{max-width:100%;min-width:0}.content-wrap .test-library,.content-wrap .mic-actions,.content-wrap .command-strip,.content-wrap .page-footer{flex-wrap:wrap}.content-wrap .test-library select{flex:1;min-width:120px}.content-wrap .table-wrap{max-width:100%;overflow-x:auto}.content-wrap .page-heading{gap:12px}.content-wrap .heading-meta{flex:none;max-width:125px}.content-wrap .ops-item{white-space:normal}.content-wrap .window-row{flex-wrap:wrap}.content-wrap .metric-foot{overflow-wrap:anywhere}
.panel-expanded .metrics-grid{grid-template-columns:repeat(4,minmax(0,1fr))}.panel-expanded .model-grid,.panel-expanded .analysis-layout,.panel-expanded .overview-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
@media(max-height:740px){.sidebar{padding-top:14px}.brand{padding-bottom:16px}.sidebar nav button{min-height:38px;padding:8px}.station-card .station-line{display:none}.sidebar-footer{padding-top:5px}}
@media(max-height:540px){.station-card,.sidebar-footer{display:none}.brand{padding-bottom:10px}.station-label{padding-bottom:6px}.sidebar nav{gap:2px}.sidebar nav button{min-height:32px;padding:6px}}
@media(max-height:320px){.sidebar{overflow-y:auto;scrollbar-width:none}}
@media(max-width:1100px){.app-shell.map-command-layout{--rail:218px;--rail-offset:250px;--detail-width:clamp(390px,48vw,530px)}.sidebar nav button{font-size:12px}.panel-expanded .metrics-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.panel-expanded .analysis-layout,.panel-expanded .model-grid,.panel-expanded .overview-grid{grid-template-columns:1fr}}
@media(max-width:760px){.sidebar{width:min(248px,calc(100vw - 20px));left:10px;top:10px;bottom:10px;z-index:20}.topbar,.nav-hidden .topbar{left:10px;right:10px}.content-wrap,.panel-expanded .content-wrap,.nav-hidden.panel-expanded .content-wrap{left:10px;right:10px;width:auto;padding:14px}.expand-toggle{display:none}.map-tools,.nav-hidden .map-tools{left:10px;bottom:165px}.map-hud,.map-legend,.map-location-card,.location-toggle{left:10px}.map-legend{max-width:calc(100vw - 20px)}.content-wrap .heading-meta{display:none}.topbar-right{min-width:0}.panel-expanded:not(.panel-hidden) .map-tools,.panel-expanded:not(.panel-hidden) .location-toggle{visibility:visible}}

/* Compact desktop navigation rail */
@media(min-width:761px){
 .app-shell.map-command-layout.nav-hidden{--rail:64px;--rail-offset:96px}
 .nav-hidden .sidebar{display:flex;width:var(--rail);padding:16px 7px 12px;align-items:stretch}
 .nav-hidden .brand{justify-content:center;padding:0 0 24px}
 .nav-hidden .brand>div:not(.brand-mark),.nav-hidden .station-label,.nav-hidden .sidebar nav button>span,.nav-hidden .sidebar-footer{display:none}
 .nav-hidden .sidebar nav button{position:relative;justify-content:center;gap:0;padding:10px 0;min-height:44px}
 .nav-hidden .sidebar nav button.active:before{left:-7px}
 .nav-hidden .sidebar nav .nav-count{position:absolute;right:0;top:0;font-size:9px;padding:1px 4px;line-height:12px}
 .nav-hidden .station-card{display:flex;justify-content:center;padding:10px 0;margin:8px 0}
 .nav-hidden .station-card-top{font-size:0;gap:0}
 .nav-hidden .station-card>strong,.nav-hidden .station-card>small,.nav-hidden .station-line{display:none}
 .nav-hidden .topbar,.nav-hidden .map-hud,.nav-hidden .map-legend,.nav-hidden .map-location-card,.nav-hidden .location-toggle,.nav-hidden .map-tools{left:var(--rail-offset)}
 .nav-hidden.panel-expanded .content-wrap{width:calc(100vw - var(--rail-offset) - 16px)}
}
</style>
