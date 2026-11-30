import {useCallback, useEffect, useRef, useState} from 'react';
import {Platform} from 'react-native';
import * as device from './platform';
import {isUrgent, supportContacts, wantsSupport} from './safety';
import {effectiveVoiceProvider} from './voice';

const origin = device.apiOrigin ?? (Platform.OS === 'web' ? '' : Platform.OS === 'android' ? 'http://10.0.2.2:8765' : 'http://127.0.0.1:8765');
const baseFeatures = {wispr:false, groq:false, google:null, support:{recordings:[],contacts:supportContacts}};
const idleVoice = {phase:'idle', status:'', needsKeyboard:false};
const makeId = () => globalThis.crypto?.randomUUID?.() || `q-${Date.now()}-${Math.random().toString(36).slice(2)}`;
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
  const [language,setDisplayLanguage]=useState('en'), [draft,setDraft]=useState('');
  const [questionProgress, setQuestionProgress] = useState(null);
  const [voiceState,setVoiceState]=useState(idleVoice);
  // Audio callbacks update the meter independently of the workspace render cycle.
  const microphoneLevel = useRef(0);
  const voiceSession = useRef(null);
  const token = useRef(''), alive = useRef(true), draftKey=useRef(''), generation=useRef(0), updates=useRef(0);
  const activeCase = useRef(null), legacyDemo = useRef(null), pendingCreation = useRef(null);
  const caseListVersion = useRef(0);
  const chain=useRef(Promise.resolve()), pendingAsk=useRef(null), draftTimer=useRef(null);
  const report = useCallback(cause => {if (alive.current) setError(cause?.message || 'Could not reach Tavomi.');}, []);
  const discardVoice = useCallback(() => {
    voiceSession.current = null;
    microphoneLevel.current = 0;
    if (alive.current) setVoiceState(idleVoice);
    return device.stopVoice({discard:true}).catch(()=>{});
  }, []);
  const clearSession = useCallback(() => {
    ++generation.current; ++updates.current; clearTimeout(draftTimer.current);
    token.current=''; activeCase.current=null; draftKey.current=''; legacyDemo.current=null;
    pendingAsk.current=null; pendingCreation.current=null;
    void discardVoice();
    device.stopSpeech();device.stopRecordingPlayback();
    setDraft('');setCases([]);setState(null);setStage('welcome');setError('');
    setQuestionProgress(null);
  }, [discardVoice]);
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
    return () => window.removeEventListener('storage', changed);
  }, [clearSession]);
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
    await discardVoice();
    if (!alive.current || generation.current!==nonce) return false;
    device.stopSpeech();device.stopRecordingPlayback();
    token.current=session.token;
    activeCase.current=session.state.caseId;
    ++updates.current;
    clearTimeout(draftTimer.current);
    await device.setValue('session',session.token);
    draftKey.current=session.state.caseId ? 'draft:'+session.state.userId+':'+session.state.caseId : '';
    const saved=draftKey.current ? await device.getValue(draftKey.current) : '';
    if (!alive.current || generation.current!==nonce) return;
    pendingAsk.current=null;
    setQuestionProgress(null);
    setDraft(saved||'');setState(session.state);setError('');
    return true;
  },[discardVoice]);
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
  useEffect(()=>{alive.current=true;boot();return()=>{alive.current=false;clearTimeout(draftTimer.current);void discardVoice();device.stopSpeech();device.stopRecordingPlayback();};},[boot,discardVoice]);
  const refresh=useCallback(async()=>{
    if (!token.current) return boot();
    const version=updates.current, key=token.current;
    try {const data=await request('state',key,undefined,false,activeCase.current);if(alive.current && token.current===key && updates.current===version)setState(data);return data;}
    catch(e){handleError(e,key);return null;}
  },[boot,handleError]);
  const processing=state?.documents?.some(d=>['queued','processing','pending'].includes(d.status));
  useEffect(()=>{if(!processing)return;const timer=setInterval(refresh,1400);return()=>clearInterval(timer);},[processing,refresh]);
  const run=useCallback((work)=>{
    setPending(v=>v+1);setError('');
    const key=token.current;
    const epoch=generation.current;
    const task=chain.current.catch(()=>{}).then(async()=>{
      if(key!==token.current || epoch!==generation.current) throw new Error('The active workspace changed. Please try again.');
      return work(key);
    });
    chain.current=task;
    return task.catch(e=>{handleError(e,key);throw e;}).finally(()=>{if(alive.current)setPending(v=>v-1);});
  },[handleError]);
  const apply=useCallback(data=>{
    if(alive.current && token.current && data.caseId===activeCase.current){++updates.current;setState(data);return data;}
    throw new Error('The active workspace changed.');
  },[]);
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
    let body={...payload,type};
    if(type==='ask'){
      if(isUrgent(body.question))throw new Error('Open Take a Moment for immediate support.');
      const fingerprint=JSON.stringify([body.question,body.language||language,body.selectedIds||[],body.focus||{},body.chatId||null]);
      if(!pendingAsk.current || pendingAsk.current.fingerprint!==fingerprint)pendingAsk.current={fingerprint,id:body.requestId||makeId()};
      body={...body,language:body.language||language,requestId:pendingAsk.current.id};
      setQuestionProgress({requestId: body.requestId, caseId: activeCase.current, chatId: body.chatId, question: body.question, message: 'Checking your records'});
    }
    try {
      const data=await request('action',key,body,false,activeCase.current);
      if (key !== token.current) throw new Error('The active account changed.');
      if(type==='ask')pendingAsk.current=null;
      return apply(data);
    } finally {
      if (alive.current && type === 'ask') setQuestionProgress(null);
    }
  }),[apply,language,run]);
  const upload=useCallback((fictional=false, folderId=null)=>run(async key=>{
    const file=await device.pickDocument();
    if(!file)return null;
    const form=new FormData();
    if(fictional)form.append('fictional','true');
    if(folderId)form.append('folderId',folderId);
    form.append('file',file);
    return apply(await request('upload',key,form,true,activeCase.current));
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
  const saveDraft=useCallback(text=>{
    setDraft(text);clearTimeout(draftTimer.current);
    const key=draftKey.current;
    if(key) {
      const safe= (isUrgent(text)||wantsSupport(text))? '' : text.replace(/\b[A-Z]{5}[0-9]{4}[A-Z]\b/gi,'[PAN hidden]').replace(/\b\d{9,18}\b/g,'[number hidden]');
      draftTimer.current=setTimeout(()=>{device.setValue(key,safe).catch(report);},160);
    }
  },[report]);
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
  // A guest's records live with the guest session, so a new session is a clean sample.
  const resetSample=useCallback(async()=>{
    await signOut();
    await startDemo();
    const sample=(await listCases())?.find(item=>item.isSampleCase);
    if (sample) return openCase(sample.id);
  },[signOut,startDemo,listCases,openCase]);
  const fetchSpeech=useCallback((answerId,part,textOnly=false)=>request('speech',token.current,{answerId,part,textOnly},false,activeCase.current),[]);
  return {fetchSpeech,state,stage,cases,startDemo,resetSample,showPicker,openCase,createCase,ready,busy:pending>0,error,refresh,act,upload,loadPreview,signIn,signOut,refreshGooglePhoto,features,voiceProvider,language,setLanguage,draft,saveDraft,questionProgress,
    voice:{starting:voiceState.phase==='starting',active:voiceState.phase==='listening',transcribing:voiceState.phase==='transcribing',
      needsKeyboard:voiceState.needsKeyboard,status:voiceState.status,microphoneLevel,start,stop},speak:device.speak,stopSpeech:device.stopSpeech,copyText:device.copyText,
    exportText:device.exportText,playRecording:device.playRecording,stopRecordingPlayback:device.stopRecordingPlayback};
}
