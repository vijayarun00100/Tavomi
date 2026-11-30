import {useCallback, useEffect, useRef, useState} from 'react';
import {Platform} from 'react-native';
import * as device from './platform';
import {isUrgent, supportContacts, wantsSupport} from './safety';
import {effectiveVoiceProvider} from './voice';

const origin = device.apiOrigin ?? (Platform.OS === 'web' ? '' : Platform.OS === 'android' ? 'http://10.0.2.2:8765' : 'http://127.0.0.1:8765');
const baseFeatures = {wispr:false, groq:false, google:null, support:{recordings:[],contacts:supportContacts}};
const idleVoice = {phase:'idle', status:'', needsKeyboard:false};
export const agentRunActive = status => ['queued','running','retry_scheduled','waiting_for_user','waiting_for_approval'].includes(status);
function readDrafts(raw, legacy) {
  if (!raw) return legacy ? { workspace: { text: legacy } } : {};
  try {
    const drafts = JSON.parse(raw);
    if (!drafts || Array.isArray(drafts) || typeof drafts !== 'object') return {};
    return Object.fromEntries(Object.entries(drafts).filter(([id, entry]) =>
      (id === 'workspace' || id.startsWith('chat:')) && entry && typeof entry.text === 'string'
      && (entry.selectedIds === undefined || (Array.isArray(entry.selectedIds)
        && entry.selectedIds.length <= 500 && entry.selectedIds.every(item => typeof item === 'string'))),
    ));
  } catch { return {}; }
}
function workspaceRequestId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  // Older native runtimes need a local retry identifier. Ownership is assigned by the server.
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, slot => {
    const value = Math.floor(Math.random() * 16);
    return (slot === 'x' ? value : (value & 3) | 8).toString(16);
  });
}

async function request(path, token, payload, multipart = false, caseId, signal) {
  const headers = {Accept:'application/json'};
  if (token) headers.Authorization = 'Bearer ' + token;
  if (caseId) headers['X-Tavomi-Case'] = caseId;
  if (payload !== undefined && !multipart) headers['Content-Type'] = 'application/json';
  const response = await fetch(origin + '/api/' + path, {
    method: payload === undefined ? 'GET' : 'POST', headers, signal,
    body: payload === undefined ? undefined : multipart ? payload : JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : 'The case could not be updated. Please try again.');
    error.status = response.status;
    error.expiredSession = Boolean(token) && response.status === 401;
    throw error;
  }
  return data;
}

async function loadFeatures() {
  const caps = await request('features').catch(() => null);
  if (typeof caps?.google !== 'boolean') {
    throw new Error('Could not load Tavomi’s sign-in options. Check your connection and try again.');
  }
  return caps;
}

export function useTavomi() {
  const [state, setState] = useState(null);
  const [stage, setStage] = useState('welcome'), [cases, setCases] = useState([]);
  const [ready, setReady] = useState(false), [error, setError] = useState(''), [pending,setPending] = useState(0);
  const [features,setFeatures]=useState(baseFeatures);
  const voiceProvider=effectiveVoiceProvider(features.voiceProvider);
  const [language,setDisplayLanguage]=useState('en'), [drafts,setDrafts]=useState({});
  const [questionProgress, setQuestionProgress] = useState(null);
  const [agentRuns, setAgentRuns] = useState([]);
  const agentRunsRef = useRef([]), runMutation = useRef(0);
  agentRunsRef.current = agentRuns;
  const [voiceState,setVoiceState]=useState(idleVoice);
  // Audio callbacks update the meter independently of the workspace render cycle.
  const microphoneLevel = useRef(0);
  const voiceSession = useRef(null);
  const token = useRef(''), alive = useRef(true), draftKey=useRef(''), generation=useRef(0), updates=useRef(0);
  const activeCase = useRef(null), legacyDemo = useRef(null), pendingCreation = useRef(null);
  const caseListVersion = useRef(0);
  const chain=useRef(Promise.resolve()), draftTimer=useRef(null), draftEntries=useRef({}), draftWrite=useRef(null);
  const report = useCallback(cause => {if (alive.current) setError(cause?.message || 'Could not reach Tavomi.');}, []);
  const flushDrafts = useCallback(() => {
    clearTimeout(draftTimer.current);
    const write = draftWrite.current;
    if (!write) return;
    draftWrite.current = null;
    const safe = Object.fromEntries(Object.entries(write.entries).map(([id, entry]) => {
      const text = entry.text || '';
      return [id, { ...entry, text: (isUrgent(text) || wantsSupport(text)) ? '' : text
        .replace(/\b[A-Z]{5}[0-9]{4}[A-Z]\b/gi, '[PAN hidden]').replace(/\b\d{9,18}\b/g, '[number hidden]') }];
    }));
    return device.setValue(write.key, JSON.stringify(safe)).catch(report);
  }, [report]);
  const discardVoice = useCallback(() => {
    voiceSession.current = null;
    microphoneLevel.current = 0;
    if (alive.current) setVoiceState(idleVoice);
    return device.stopVoice({discard:true}).catch(()=>{});
  }, []);
  const clearSession = useCallback(() => {
    ++generation.current; ++updates.current; void flushDrafts();
    token.current=''; activeCase.current=null; draftKey.current=''; legacyDemo.current=null;
    pendingCreation.current=null;
    void discardVoice();
    device.stopSpeech();device.stopRecordingPlayback();
    draftEntries.current={};setDrafts({});setCases([]);setState(null);setStage('welcome');setError('');
    setQuestionProgress(null);
    setAgentRuns([]);
  }, [discardVoice,flushDrafts]);
  const handleError = useCallback((e, key) => {
    if (key !== token.current) return;
    if (key && e.expiredSession) {
      clearSession();
      void device.getValue('session').then(stored => {
        if (stored === key) return device.setValue('session',null);
      }).catch(report);
    }
    report(e);
  }, [clearSession,report]);
  useEffect(() => {
    if (Platform.OS !== 'web') return;
    // Other tabs share browser storage. Unmount any private reader as soon as identity changes.
    const changed = e => {
      if ((e.key === 'tavomi:session' || e.key === null) && token.current && e.newValue !== token.current) clearSession();
    };
    window.addEventListener('storage', changed);
    window.addEventListener('pagehide', flushDrafts);
    return () => {
      window.removeEventListener('storage', changed);
      window.removeEventListener('pagehide', flushDrafts);
    };
  }, [clearSession,flushDrafts]);
  const listCases = useCallback(async (key = token.current) => {
    const version = ++caseListVersion.current;
    try {
      const list = await request('cases', key);
      if (alive.current && key === token.current && version === caseListVersion.current) {
        setCases(list);
        return list;
      }
    } catch(e) { handleError(e,key); throw e; }
  }, [handleError]);
  const switchCase=useCallback(async(session)=>{
    const nonce=++generation.current;
    await flushDrafts();
    await discardVoice();
    if (!alive.current || generation.current!==nonce) return false;
    device.stopSpeech();device.stopRecordingPlayback();
    token.current=session.token;
    activeCase.current=session.state.caseId;
    ++updates.current;
    await device.setValue('session',session.token);
    const suffix = session.state.caseId ? `${session.state.userId}:${session.state.caseId}` : '';
    const storageKey = suffix ? 'drafts:' + suffix : '';
    const saved = storageKey ? await device.getValue(storageKey) : null;
    const legacy = suffix && !saved ? await device.getValue('draft:' + suffix) : null;
    if (!alive.current || generation.current!==nonce) return;
    draftKey.current=storageKey;
    draftEntries.current=readDrafts(saved,legacy);
    setQuestionProgress(null);
    setAgentRuns(session.state.agentRuns || []);
    setDrafts(draftEntries.current);setState(session.state);setError('');
    return true;
  },[discardVoice,flushDrafts]);
  const enterPicker = useCallback(async (session) => {
    if (!await switchCase(session)) return;
    await device.setValue('entry', session.state.isDemo ? 'guest' : 'google');
    legacyDemo.current = null;
    setCases([]); setStage('picker');
    await listCases(session.token);
    return session.state;
  }, [listCases,switchCase]);
  const boot=useCallback(async()=>{
    setError('');
    try {
      const [caps,stored,lang,entry]=await Promise.all([loadFeatures(),device.getValue('session'),device.getValue('language'),device.getValue('entry')]);
      if (!alive.current) return;
      setFeatures({...baseFeatures,...caps});
      if (['en','ta','hi'].includes(lang)) setDisplayLanguage(lang);
      if (stored) {
        try {
          const session={token:stored,state:await request('state',stored)};
          if(session.state.isDemo && entry !== 'guest') legacyDemo.current=stored;
          else await enterPicker(session);
        } catch (e) {
          if(e.status!==401) throw e;
          await device.setValue('session',null);
        }
      }
    } catch(e) {report(e);}
    finally {if(alive.current)setReady(true);}
  },[report,enterPicker]);
  useEffect(()=>{alive.current=true;boot();return()=>{alive.current=false;void flushDrafts();void discardVoice();device.stopSpeech();device.stopRecordingPlayback();};},[boot,discardVoice,flushDrafts]);
  const refresh=useCallback(async()=>{
    if (!token.current) return boot();
    const version=updates.current, key=token.current;
    try {const data=await request('state',key,undefined,false,activeCase.current);if(alive.current && token.current===key && updates.current===version)setState(data);return data;}
    catch(e){handleError(e,key);return null;}
  },[boot,handleError]);
  const processing=state?.documents?.some(d=>d.searchCoverage==='pending' || ['queued','processing','pending'].includes(d.status));
  useEffect(()=>{if(!processing)return;const timer=setInterval(refresh,1400);return()=>clearInterval(timer);},[processing,refresh]);
  const run=useCallback((work, reportFailure=true)=>{
    setPending(v=>v+1);setError('');
    const key=token.current;
    const epoch=generation.current;
    const task=chain.current.catch(()=>{}).then(async()=>{
      if(key!==token.current || epoch!==generation.current) throw new Error('The active workspace changed. Please try again.');
      return work(key);
    });
    chain.current=task;
    return task.catch(e=>{
      if (reportFailure || e.expiredSession) handleError(e,key);
      throw e;
    }).finally(()=>{if(alive.current)setPending(v=>v-1);});
  },[handleError]);
  const apply=useCallback(data=>{
    if(alive.current && token.current && data.caseId===activeCase.current){++updates.current;setState(data);return data;}
    throw new Error('The active workspace changed.');
  },[]);
  const rememberRun = useCallback(snapshot => {
    setAgentRuns(current => {
      const prior = current.find(item => item.id === snapshot.id);
      const events = new Map([...(prior?.events || []), ...snapshot.events].map(event => [event.sequence,event]));
      return [{...snapshot, events:[...events.values()].sort((a,b)=>a.sequence-b.sequence).slice(-20)},
        ...current.filter(item => item.id !== snapshot.id)].slice(0,30);
    });
  }, []);
  const trackedRuns = agentRuns.filter(item => agentRunActive(item.status)).map(item => item.id).sort().join(',');
  useEffect(() => {
    if (!trackedRuns) return;
    const controller = new AbortController();
    const key = token.current, cid = activeCase.current;
    let timer;
    const current = () => !controller.signal.aborted && token.current === key && activeCase.current === cid;
    async function poll() {
      const mutation = runMutation.current;
      await Promise.all(trackedRuns.split(',').map(async id => {
        const cursor = agentRunsRef.current.find(item => item.id === id)?.cursor || 0;
        try {
          const snapshot = await request(`agent-runs/${id}/events?after=${cursor}`,key,undefined,false,cid,controller.signal);
          if (!current() || mutation !== runMutation.current) return;
          rememberRun(snapshot);
          if (snapshot.status === 'succeeded') await refresh();
        } catch (error) {
          if (!current()) return;
          if (error.expiredSession) handleError(error,key);
          else if (!error.status) setAgentRuns(items => items.map(item => item.id === id ? {...item, offline:true} : item));
        }
      }));
      if (current()) timer = setTimeout(poll,900);
    }
    void poll();
    return () => { clearTimeout(timer); controller.abort(); };
  }, [trackedRuns,handleError,rememberRun,refresh]);
  const controlRun = useCallback((id,command,body={}) => run(async key => {
    runMutation.current++;
    const cid = activeCase.current;
    const data = await request(`agent-runs/${id}/${command}`,key,body,false,cid);
    if (key === token.current && cid === activeCase.current) rememberRun(data);
    if (data.status === 'succeeded') await refresh();
    return data;
  }), [run,rememberRun,refresh]);
  const progressId = questionProgress?.requestId;
  const progressCase = questionProgress?.caseId;
  useEffect(() => {
    if (!progressId) return;
    const controller = new AbortController();
    const sessionKey = token.current;
    async function poll() {
      try {
        const data = await request(`questions/${encodeURIComponent(progressId)}/progress`,
          sessionKey, undefined, false, progressCase, controller.signal);
        if (controller.signal.aborted || token.current !== sessionKey || activeCase.current !== progressCase || !data.activity) return;
        setQuestionProgress(current => current?.requestId === progressId && current?.caseId === progressCase && current.message !== data.activity
          ? {...current, message: data.activity, steps: data.steps} : current);
      } catch (error) {
        // The question request reports errors. A poll can arrive before its reservation exists.
        if (error.status === 401 || error.status === 409) return;
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 350);
    }
    let timer = setTimeout(poll, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [progressId, progressCase]);
  const act=useCallback((type,payload={})=>run(async key=>{
    const body={...payload,type};
    if(type==='ask'){
      if(isUrgent(body.question))throw new Error('Open Take a Moment for immediate support.');
      if (features.agentRuns) {
        const cid = activeCase.current;
        const snapshot = await request('agent-runs',key,body,false,cid);
        if (key !== token.current || cid !== activeCase.current) throw new Error('The active workspace changed.');
        rememberRun(snapshot);
        if (snapshot.status === 'succeeded') await refresh();
        return {answerId:snapshot.answerId, runId:snapshot.id};
      }
      setQuestionProgress({requestId: body.requestId, caseId: activeCase.current, chatId: body.chatId, question: body.question,
        selectedIds: body.selectedIds, message: 'Checking your records'});
    }
    try {
      const data=await request('action',key,body,false,activeCase.current);
      if (key !== token.current) throw new Error('The active account changed.');
      return apply(data);
    } finally {
      if (alive.current && type === 'ask') setQuestionProgress(null);
    }
  }, type!=='ask'),[apply,features.agentRuns,rememberRun,refresh,run]);
  const upload=useCallback((fictional=false, folderId=null, replaces=null)=>run(async key=>{
    const files=await device.pickDocument();
    if(!files?.length)return null;
    let latest = null;
    const failed = [];
    for (const file of files) {
      const form = new FormData();
      if (fictional) form.append('fictional','true');
      if (folderId) form.append('folderId',folderId);
      if (replaces) form.append('replacesDocumentId',replaces);
      form.append('file',file);
      try {
        latest = apply(await request('upload',key,form,true,activeCase.current));
        failed.push(...(latest.uploadIssues || []));
      } catch (error) {
        if (error.expiredSession || error.status === 409) throw error;
        failed.push(`${file.name || 'File'}: ${error.message}`);
      }
    }
    if (failed.length) throw new Error(failed.join('\n'));
    return latest;
  }),[apply,run]);
  const photoAttempt = useRef(null);
  const updateGooglePhoto = useCallback(async (key, userId, idToken) => {
    if (!idToken || !key || !alive.current || token.current !== key) return null;
    const result = await request('session/google/photo', key, {idToken});
    if (!alive.current || token.current !== key) return null;
    ++updates.current;
    setState(current => current?.userId === userId ? {...current, userPicture:result.userPicture} : current);
    const available = await listCases(key);
    const currentCase = activeCase.current;
    if (available && currentCase && !available.some(item => item.id === currentCase)) {
      // A changed Google entitlement can move the session out of a restricted case.
      setStage('picker');
      const state = await request('state', key);
      if (alive.current && token.current === key && activeCase.current === currentCase) {
        await switchCase({token:key, state});
      }
    }
    return result;
  }, [listCases, switchCase]);
  const profileId = state?.isDemo ? null : state?.userId;
  useEffect(() => {
    const key = token.current;
    if (Platform.OS === 'web' || !profileId || !key ||
        !features.googleClientId || photoAttempt.current === key) return;
    photoAttempt.current = key;
    // A restored session can predate verified-email workspaces. Refresh silently once per token.
    void device.silentGoogleIdToken({googleClientId:features.googleClientId, apiBase:origin})
      .then(idToken => updateGooglePhoto(key, profileId, idToken))
      .catch(() => {}); // A missing Google session can be reconnected explicitly from Settings.
  }, [profileId, features.googleClientId, updateGooglePhoto]);
  const refreshGooglePhoto = useCallback((credential) => run(async key => {
    if (!profileId) return null;
    const idToken = typeof credential === 'string' ? credential
      : await device.googleIdToken({googleClientId:features.googleClientId,apiBase:origin});
    return updateGooglePhoto(key, profileId, idToken);
  }), [profileId, features.googleClientId, run, updateGooglePhoto]);
  const signIn=useCallback((credential)=>run(async()=>{
    const idToken=typeof credential === 'string' ? credential : await device.googleIdToken({googleClientId:features.googleClientId,apiBase:origin});
    if(!idToken)return null;
    const session=await request('session/google',null,{idToken});
    return enterPicker(session);
  }),[features.googleClientId,run,enterPicker]);
  const startDemo=useCallback(()=>run(async()=>{
    let session;
    if (legacyDemo.current) {
      try { session={token:legacyDemo.current,state:await request('state',legacyDemo.current)}; }
      catch(e){if(e.status!==401)throw e;}
    }
    return enterPicker(session || await request('session/demo',null,{}));
  }),[run,enterPicker]);
  const showPicker=useCallback(()=>run(async key=>{
    await discardVoice();
    device.stopSpeech();device.stopRecordingPlayback();
    setStage('picker');setCases([]);await listCases(key);
  }),[listCases,run,discardVoice]);
  const openCase=useCallback((caseId)=>run(async key=>{
    const data=await request('cases/select',key,{caseId});
    if (token.current!==key) return;
    if (await switchCase({token:key,state:data})) {
      setStage('workspace');
      return data;
    }
  }),[run,switchCase]);
  const createCase=useCallback((rawName)=>run(async key=>{
    const name=rawName.trim();
    if (!name || name.length>120) throw new Error('Enter a workspace name of 1 to 120 characters.');
    if (pendingCreation.current?.name!==name) pendingCreation.current={name,requestId:workspaceRequestId()};
    const data=await request('cases/create',key,pendingCreation.current);
    if (token.current!==key) return;
    pendingCreation.current=null;
    if (await switchCase({token:key,state:data})) {
      setStage('workspace');
      return data;
    }
  }),[run,switchCase]);
  const setLanguage=useCallback(code=>{if(['ta','hi','en'].includes(code)){setDisplayLanguage(code);device.setValue('language',code).catch(report);}},[report]);
  const saveDraft=useCallback((id, update)=>{
    const current = draftEntries.current[id] || {};
    const next = typeof update === 'function' ? update(current) : { ...current, ...update };
    if (next === current) return;
    const entries = { ...draftEntries.current };
    if (next.text || Array.isArray(next.selectedIds)) entries[id] = next;
    else delete entries[id];
    draftEntries.current = entries;
    setDrafts(entries);
    const key=draftKey.current;
    if(key) {
      draftWrite.current={key,entries};
      clearTimeout(draftTimer.current);
      draftTimer.current=setTimeout(flushDrafts,160);
    }
  },[flushDrafts]);
  const start=useCallback(async onText=>{
    if (voiceSession.current) return;
    const session = {};
    voiceSession.current = session;
    const current = () => alive.current && voiceSession.current === session;
    const onPhase = (phase, status) => {
      if (!current()) return;
      if (phase !== 'listening') microphoneLevel.current = 0;
      setVoiceState({phase, status, needsKeyboard:false});
    };
    const onEnd = (status = '', needsKeyboard = false) => {
      if (!current()) return;
      voiceSession.current = null;
      microphoneLevel.current = 0;
      setVoiceState({phase:'idle', status, needsKeyboard});
    };
    onPhase('starting', 'Starting microphone…');
    setError('');
    const onLevel = value => {
      if (current()) microphoneLevel.current = Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
    };
    try {
      device.stopSpeech();device.stopRecordingPlayback();
      await device.startVoice({
        language, token:token.current, apiBase:origin, voiceProvider,
        voiceMaxSeconds:features.voiceMaxSeconds, onPhase, onLevel, onEnd,
        onText:text=>{ if (current()) onText(text); },
      });
    } catch(e) { onEnd(e?.message || 'Voice input could not start. Try again or type.', true); }
  },[voiceProvider,features.voiceMaxSeconds,language]);
  const stop=useCallback(async options=>{
    if (options?.discard) return discardVoice();
    const session = voiceSession.current;
    if (!session) return;
    try {await device.stopVoice(options);} catch(e) {
      if (alive.current && voiceSession.current === session) {
        void discardVoice();
        setVoiceState({phase:'idle',status:e.message || 'Voice input stopped.',needsKeyboard:true});
      }
    }
  },[discardVoice]);
  const loadPreview=useCallback(async (id,{page=1,sheet=1,locator=''}={})=>{
    const key = token.current;
    try {
      return await request('files/'+encodeURIComponent(id)+'/preview?page='+page+'&sheet='+sheet,key,locator ? {locator} : undefined,false,activeCase.current);
    } catch(e) {
      if(e.expiredSession) handleError(e,key);
      throw e;
    }
  },[handleError]);
  const signOut=useCallback(()=>run(async key=>{
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 6000);
    const revoke = request('session/logout',key,{},false,undefined,controller.signal)
      .then(() => true, e => e.status === 401).finally(() => clearTimeout(timeout));
    clearSession();
    await Promise.all([device.setValue('session',null),device.setValue('entry',null)]);
    if (!await revoke) setError('You signed out on this device. Tavomi could not confirm the server sign-out.');
  }),[run,clearSession]);
  const inviteFamily = useCallback(() => run(key => request('cases/invite',key,{},false,activeCase.current)), [run]);
  const joinFamily = useCallback(inviteToken => run(async key => {
    const data = await request('cases/join',key,{inviteToken});
    if (await switchCase({token:key,state:data})) {
      setStage('workspace');
      await listCases(key);
      return data;
    }
    return null;
  }), [run,switchCase,listCases]);
  const familyMembers = useCallback(() => request('cases/members',token.current,undefined,false,activeCase.current), []);
  const removeFamily = useCallback(id => run(async key => {
    const response = await fetch(origin + '/api/cases/members/' + encodeURIComponent(id), { method:'DELETE',
      headers:{Authorization:'Bearer '+key,'X-Tavomi-Case':activeCase.current || ''} });
    if (!response.ok) throw new Error((await response.json().catch(()=>({}))).detail || 'Could not remove access.');
    return true;
  }), [run]);
  const unlockPdf = useCallback((id,password,folderId) => run(async key =>
    apply(await request(`files/${encodeURIComponent(id)}/unlock`,key,{password,folderId},false,activeCase.current))), [apply,run]);
  // A guest's records live with the guest session, so a new session is a clean sample.
  const resetSample=useCallback(async()=>{
    await signOut();
    await startDemo();
    const sample=(await listCases())?.find(item=>item.isSampleCase);
    if (sample) return openCase(sample.id);
  },[signOut,startDemo,listCases,openCase]);
  const fetchSpeech=useCallback((answerId,part,textOnly=false)=>request('speech',token.current,{answerId,part,textOnly},false,activeCase.current),[]);
  return {fetchSpeech,state,stage,cases,startDemo,resetSample,showPicker,openCase,createCase,ready,busy:pending>0,error,refresh,act,upload,loadPreview,signIn,signOut,refreshGooglePhoto,features,voiceProvider,language,setLanguage,drafts,saveDraft,questionProgress,agentRuns,controlRun,
    voice:{starting:voiceState.phase==='starting',active:voiceState.phase==='listening',transcribing:voiceState.phase==='transcribing',
      needsKeyboard:voiceState.needsKeyboard,status:voiceState.status,microphoneLevel,start,stop},speak:device.speak,stopSpeech:device.stopSpeech,copyText:device.copyText,
    exportText:device.exportText,playRecording:device.playRecording,stopRecordingPlayback:device.stopRecordingPlayback,
    inviteFamily,joinFamily,familyMembers,removeFamily,unlockPdf};
}
