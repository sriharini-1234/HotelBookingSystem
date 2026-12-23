import React, { useState, useEffect, useCallback, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import { API_BASE, api } from './api';
import './style.css';
import './booking-filters.css';
import './simulator.css';
import './customer.css';

const dateString = (d) => [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
const tomorrow = () => {const d = new Date(); d.setDate(d.getDate()+1); return dateString(d);};
const nextDate = (value) => {const [year,month,day]=value.split('-').map(Number);return dateString(new Date(year,month-1,day+1));};
const minutesOfDay = (value) => {const [hours,minutes]=value.split(':').map(Number);return hours*60+minutes;};
const timeAfter = (value,minutes) => {const total=minutesOfDay(value)+minutes;return String(Math.floor(total/60)).padStart(2,'0')+':'+String(total%60).padStart(2,'0');};
const validDayUse = (start,end) => start>='09:00'&&end<='17:00'&&minutesOfDay(end)-minutesOfDay(start)>=60;
const bookingWindow = (type,start,end,startTime,endTime) => type==='day_use'
  ? {check_in:start,check_out:start,check_in_time:startTime,check_out_time:endTime}
  : {check_in:start,check_out:end};
const rateLabel = (type) => type==='day_use'?'overnight rate; day-use pricing not configured':'/ night';
const stayLabel = (booking) => booking.check_in_time
  ? `${booking.check_in} ${booking.check_in_time.slice(0,5)} → ${booking.check_out} ${booking.check_out_time.slice(0,5)}`
  : `${booking.check_in} → ${booking.check_out}`;
const money = (n) => new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR', maximumFractionDigits:0}).format(Number(n));
const channels = {website:'Website',front_desk:'Front desk',travel_site:'Travel site'};

function App(){
  const [user,setUser] = useState(null);
  const [checkingSession,setCheckingSession] = useState(true);
  useEffect(()=>{
    let active=true;
    api('/auth/me').then(current=>{if(active)setUser(current);})
      .catch(()=>{})
      .finally(()=>{if(active)setCheckingSession(false);});
    return ()=>{active=false;};
  },[]);

  if(checkingSession)return <main className="auth-loading">Checking your session…</main>;
  if(!user)return <Login onLogin={setUser}/>;
  if(user.role==='customer')return <CustomerPortal user={user} onLogout={()=>setUser(null)}/>;
  return <Workspace user={user} onLogout={()=>setUser(null)}/>;
}

function Login({onLogin}){
  const [username,setUsername]=useState('');
  const [password,setPassword]=useState('');
  const [displayName,setDisplayName]=useState('');
  const [registering,setRegistering]=useState(false);
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  async function submit(e){
    e.preventDefault();setBusy(true);setError('');
    try {
      const current=await api(registering?'/auth/register':'/auth/login',{
        method:'POST',
        body:JSON.stringify(registering?{username,password,display_name:displayName}:{username,password})
      });
      onLogin(current);
    } catch(e) {setError(e.message);}
    finally {setBusy(false);}
  }
  return <div className="login-page"><section className="login-card panel">
    <div className="brand login-brand"><span className="brandmark">H</span><div>Harbor &amp; Pine<small>RESERVATIONS</small></div></div>
    <div className="eyebrow">HOTEL BOOKINGS</div><h1>{registering?'Create customer account':'Sign in'}</h1><p>{registering?'Create an account to book rooms and manage your reservations.':'Sign in to manage bookings. Customers can create an account here.'}</p>
    {error&&<div className="alert bad" role="alert">{error}</div>}
    <form onSubmit={submit}>
      {registering&&<><label htmlFor="display-name">Full name</label><input id="display-name" autoComplete="name" required maxLength="120" value={displayName} onChange={e=>setDisplayName(e.target.value)}/></>}
      <label htmlFor="username">Username</label><input id="username" autoComplete="username" required minLength={registering?3:undefined} maxLength={registering?64:undefined} pattern={registering?'[a-zA-Z0-9_.-]+':undefined} value={username} onChange={e=>setUsername(e.target.value)}/>
      <PasswordField id="password" label={'Password'+(registering?' (at least 8 characters)':'')} autoComplete={registering?'new-password':'current-password'} minLength={registering?8:undefined} value={password} onChange={e=>setPassword(e.target.value)}/>
      <button className="primary full" disabled={busy}>{busy?(registering?'Creating account…':'Signing in…'):registering?'Create account':'Sign in'}</button>
    </form>
    <button className="auth-toggle" type="button" disabled={busy} onClick={()=>{setRegistering(!registering);setError('');}}>{registering?'Already have an account? Sign in':'New customer? Create an account'}</button>
  </section></div>;
}

function PasswordField({id,label,value,onChange,autoComplete,minLength,maxLength}){
  const [visible,setVisible]=useState(false);
  return <div className="password-field">
    <label htmlFor={id}>{label}</label>
    <div className="password-control">
      <input id={id} type={visible?'text':'password'} autoComplete={autoComplete} required minLength={minLength} maxLength={maxLength} value={value} onChange={onChange}/>
      <button className="password-toggle" type="button" aria-label={(visible?'Hide ':'Show ')+label} aria-pressed={visible} onClick={()=>setVisible(!visible)}>{visible?'Hide':'Show'}</button>
    </div>
  </div>;
}

function CustomerPortal({user,onLogout}){
  const [tab,setTab]=useState('Availability');
  const [bookingType,setBookingType]=useState('overnight');
  const [start,setStart]=useState(dateString(new Date()));
  const [end,setEnd]=useState(tomorrow());
  const [checkInTime,setCheckInTime]=useState('09:00');
  const [checkOutTime,setCheckOutTime]=useState('10:00');
  const [rooms,setRooms]=useState([]);
  const [reservations,setReservations]=useState([]);
  const [selection,setSelection]=useState(null);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [live,setLive]=useState(false);
  const refreshRef=useRef(null);
  const valid=bookingType==='day_use'
    ? Boolean(start&&validDayUse(checkInTime,checkOutTime))
    : Boolean(start&&end&&end>start);

  const refresh=useCallback(async()=>{
    if(!valid){setRooms([]);setError(bookingType==='day_use'?'Choose day-use times between 09:00 and 17:00, at least one hour apart.':'Check-out must be after check-in.');setLoading(false);return;}
    try{
      const [available,ownBookings]=await Promise.all([
        api('/rooms?'+new URLSearchParams(bookingWindow(bookingType,start,end,checkInTime,checkOutTime))),
        api('/bookings')
      ]);
      setRooms(available);
      setReservations(ownBookings);
      setError('');
    }catch(e){setError(e.message);setRooms([]);setReservations([]);}
    finally{setLoading(false);}
  },[start,end,bookingType,checkInTime,checkOutTime,valid]);

  useEffect(()=>{refreshRef.current=refresh;},[refresh]);
  useEffect(()=>{setLoading(true);refresh();},[refresh]);
  useEffect(()=>{
    let closed=false;
    let retryTimer;
    let heartbeat;
    let retryDelay=1000;
    let socket;
    const connect=()=>{
      if(closed)return;
      socket=new WebSocket(API_BASE.replace(/^http/,'ws')+'/ws');
      socket.onopen=()=>{
        setLive(true);retryDelay=1000;
        heartbeat=setInterval(()=>{if(socket.readyState===WebSocket.OPEN)socket.send('ping');},30000);
      };
      socket.onmessage=event=>{
        try{if(JSON.parse(event.data).type==='booking_changed')refreshRef.current?.();}
        catch{setError('Received an invalid live update from the service.');}
      };
      socket.onclose=()=>{
        setLive(false);clearInterval(heartbeat);
        if(!closed){retryTimer=setTimeout(connect,retryDelay);retryDelay=Math.min(retryDelay*2,30000);}
      };
      socket.onerror=()=>socket.close();
    };
    connect();
    const fallback=setInterval(()=>refreshRef.current?.(),30000);
    return ()=>{
      closed=true;clearTimeout(retryTimer);clearInterval(heartbeat);clearInterval(fallback);
      socket?.close();
    };
  },[]);

  async function bookRoom(event){
    event.preventDefault();
    if(!selection||busy||!valid)return;
    setBusy(true);setNotice('');
    try{
      const booking=await api('/customer/bookings',{
        method:'POST',
        body:JSON.stringify({room_id:selection.id,...bookingWindow(bookingType,start,end,checkInTime,checkOutTime)})
      });
      setNotice({kind:'good',text:'Reservation #'+booking.id+' confirmed.'});
      setSelection(null);
      setTab('My bookings');
      refresh();
    }catch(e){setNotice({kind:'bad',text:e.message});if(e.status===409)setSelection(null);}
    finally{setBusy(false);}
  }

  async function cancelReservation(booking){
    if(busy||!window.confirm('Cancel your reservation #'+booking.id+'?'))return;
    setBusy(true);setNotice('');
    try{
      await api('/bookings/'+booking.id+'/cancel',{method:'PATCH'});
      setNotice({kind:'good',text:'Reservation #'+booking.id+' cancelled.'});
      refresh();
    }catch(e){setNotice({kind:'bad',text:e.message});}
    finally{setBusy(false);}
  }

  async function logout(){
    try{await api('/auth/logout',{method:'POST'});onLogout();}
    catch(e){setError(e.message);}
  }

  return <div className="shell">
    <aside>
      <div className="brand"><span className="brandmark">H</span><div>Harbor &amp; Pine<small>GUEST BOOKINGS</small></div></div>
      <nav>{['Availability','My bookings'].map(page=><button key={page} className={tab===page?'nav active':'nav'} onClick={()=>{setTab(page);setNotice('');setSelection(null);}}>{page==='Availability'?'▦':'≡'} <span>{page}</span></button>)}</nav>
      <div className="asidebottom"><span className={'dot '+(live?'online':'')}/>{live?'Live updates connected':'Live updates reconnecting'}<small>{user.display_name||user.username}</small><button className="logout" onClick={logout}>Sign out</button></div>
    </aside>
    <main>
      <header><div><div className="eyebrow">HARBOR &amp; PINE HOTEL</div><h1>{tab==='Availability'?'Book a room':'My bookings'}</h1><p>Welcome, {user.display_name||user.username}</p></div></header>
      {error&&<div className="alert bad" role="alert">{error}<button onClick={()=>{setError('');refresh();}}>Retry</button></div>}
      {notice&&<div className={'alert '+notice.kind} role="status">{notice.text}<button onClick={()=>setNotice('')}>Dismiss</button></div>}
      {tab==='Availability'?<>
        <section className="panel filters">
          <div><label htmlFor="customer-booking-type">Booking type</label><select id="customer-booking-type" value={bookingType} onChange={e=>{const type=e.target.value;setBookingType(type);setEnd(type==='day_use'?start:nextDate(start));setCheckInTime('09:00');setCheckOutTime('10:00');}}><option value="overnight">Overnight stay</option><option value="day_use">Day use (09:00–17:00)</option></select></div>
          {bookingType==='day_use'?<>
            <div><label htmlFor="customer-day-date">Date</label><input id="customer-day-date" type="date" value={start} onChange={e=>{setStart(e.target.value);setEnd(e.target.value);}}/></div>
            <div><label htmlFor="customer-day-start">Start time</label><input id="customer-day-start" type="time" min="09:00" max="16:00" step="900" value={checkInTime} onChange={e=>setCheckInTime(e.target.value)}/></div>
            <div><label htmlFor="customer-day-end">End time</label><input id="customer-day-end" type="time" min={timeAfter(checkInTime,60)} max="17:00" step="900" value={checkOutTime} onChange={e=>setCheckOutTime(e.target.value)}/></div>
          </>:<>
            <div><label htmlFor="customer-start">Check-in</label><input id="customer-start" type="date" value={start} onChange={e=>setStart(e.target.value)}/></div>
            <div><label htmlFor="customer-end">Check-out</label><input id="customer-end" type="date" min={start} value={end} onChange={e=>setEnd(e.target.value)}/></div>
          </>}
          <div className="refresh"><span>{live?'Live availability':'Connecting to service'}</span><button className="secondary" onClick={refresh} disabled={!valid}>Refresh</button></div>
        </section>
        {loading&&<p className="muted">Loading room availability…</p>}
        <div className="room-grid">{rooms.map(room=><article className="room panel" key={room.id}>
          <div className="room-top"><span className="room-num">ROOM {room.room_number}</span><span className={'pill '+(room.available?'available':'unavailable')}>{room.available?'Available':'Booked'}</span></div>
          <h3>{room.room_type}</h3><p>Up to {room.capacity} guests · {room.hotel_name}</p>
          <div className="room-bottom"><div><strong>{money(room.nightly_rate)}</strong><small> {rateLabel(bookingType)}</small></div><button className="primary" disabled={!room.available||busy} onClick={()=>{setSelection(room);setNotice('');}}>Book room</button></div>
        </article>)}</div>
        {!loading&&!rooms.length&&!error&&<p>No rooms in inventory for these dates.</p>}
      </>:<section className="panel history">
        <div className="section-title"><h2>Your reservations</h2><button className="secondary" onClick={refresh}>Refresh</button></div>
        <div className="table-wrap"><table><thead><tr><th>Booking</th><th>Room</th><th>Stay</th><th>Status</th><th>Action</th></tr></thead><tbody>
          {reservations.map(booking=><tr key={booking.id}><td>#{booking.id}</td><td>{booking.room_number}<small>{booking.room_type}</small></td><td>{stayLabel(booking)}</td><td><span className={'pill '+(booking.status==='confirmed'?'available':'unavailable')}>{booking.status}</span></td><td>{booking.status==='confirmed'&&<button className="secondary" disabled={busy} onClick={()=>cancelReservation(booking)}>Cancel</button>}</td></tr>)}
        </tbody></table></div>
        {!reservations.length&&<p className="muted">You don’t have any reservations yet.</p>}
      </section>}
      <p className="footnote">Your bookings are private to your account. Room availability is confirmed when your reservation is submitted.</p>
    </main>
    {selection&&<div className="overlay" onClick={()=>!busy&&setSelection(null)}><section className="modal panel" role="dialog" aria-modal="true" aria-labelledby="customer-reserve-title" onClick={e=>e.stopPropagation()}>
      <div className="section-title"><h2 id="customer-reserve-title">Reserve room {selection.room_number}</h2><button className="secondary" disabled={busy} onClick={()=>setSelection(null)}>Close</button></div>
      <p>{selection.room_type} · {money(selection.nightly_rate)} {rateLabel(bookingType)}</p>
      <form onSubmit={bookRoom}><div className="summary"><div>Guest <strong>{user.display_name||user.username}</strong></div><div>{bookingType==='day_use'?'Day use':'Check-in'} <strong>{bookingType==='day_use'?`${start} ${checkInTime}`:start}</strong></div><div>{bookingType==='day_use'?'End time':'Check-out'} <strong>{bookingType==='day_use'?checkOutTime:end}</strong></div></div><button className="primary full" disabled={busy||!valid}>{busy?'Confirming…':'Confirm reservation'}</button></form>
    </section></div>}
  </div>;
}

function Workspace({user,onLogout}){
  const [tab,setTab]=useState('Availability');
  const [channel,setChannel]=useState('website');
  const [bookingType,setBookingType]=useState('overnight');
  const [start,setStart]=useState(dateString(new Date()));
  const [end,setEnd]=useState(tomorrow());
  const [checkInTime,setCheckInTime]=useState('09:00');
  const [checkOutTime,setCheckOutTime]=useState('10:00');
  const [rooms,setRooms]=useState([]);
  const [reservations,setReservations]=useState([]);
  const [staff,setStaff]=useState([]);
  const [bookingFilters,setBookingFilters]=useState({stay_start:'',stay_end:'',channel:'',status:'',search:''});
  const [appliedBookingFilters,setAppliedBookingFilters]=useState(bookingFilters);
  const [simulationRoom,setSimulationRoom]=useState('');
  const [simulationResults,setSimulationResults]=useState([]);
  const [lastUpdate,setLastUpdate]=useState(null);
  const [live,setLive]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [selection,setSelection]=useState(null);
  const [guest,setGuest]=useState('');
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);
  const [staffUsername,setStaffUsername]=useState('');
  const [staffPassword,setStaffPassword]=useState('');
  const [currentAdminPassword,setCurrentAdminPassword]=useState('');
  const [newAdminPassword,setNewAdminPassword]=useState('');
  const [confirmAdminPassword,setConfirmAdminPassword]=useState('');
  const version=useRef(0);
  const refreshRef=useRef(null);
  const valid=bookingType==='day_use'
    ? Boolean(start&&validDayUse(checkInTime,checkOutTime))
    : Boolean(start&&end&&end>start);

  const refresh=useCallback(async()=>{
    if(!valid){setRooms([]);setError(bookingType==='day_use'?'Choose day-use times between 09:00 and 17:00, at least one hour apart.':'Check-out must be after check-in.');setLoading(false);return;}
    const current=++version.current;
    try{
      const filters=tab==='Booking history'?appliedBookingFilters:{};
      const query=new URLSearchParams(Object.entries(filters).filter(([,value])=>value));
      const [r,b]=await Promise.all([
        api('/rooms?'+new URLSearchParams(bookingWindow(bookingType,start,end,checkInTime,checkOutTime))),
        api('/bookings'+(query.size?'?'+query:''))
      ]);
      if(current!==version.current)return;
      setRooms(r);setReservations(b);setLastUpdate(new Date());setError('');
    }catch(e){if(current===version.current){setError(e.message);setRooms([]);setReservations([]);setLastUpdate(null);}}
    finally{if(current===version.current)setLoading(false);}
  },[start,end,bookingType,checkInTime,checkOutTime,valid,tab,appliedBookingFilters]);

  useEffect(()=>{refreshRef.current=refresh;},[refresh]);
  useEffect(()=>{
    setLoading(true);setLastUpdate(null);setRooms([]);setSelection(null);refresh();
  },[refresh]);
  useEffect(()=>{
    if(!rooms.some(room=>room.available&&String(room.id)===simulationRoom)){
      const firstAvailable=rooms.find(room=>room.available);
      setSimulationRoom(firstAvailable?String(firstAvailable.id):'');
    }
  },[rooms,simulationRoom]);

  useEffect(()=>{
    let closed=false;
    let retryTimer;
    let heartbeat;
    let retryDelay=1000;
    let socket;
    const connect=()=>{
      if(closed)return;
      socket=new WebSocket(API_BASE.replace(/^http/,'ws')+'/ws');
      socket.onopen=()=>{
        setLive(true);retryDelay=1000;
        heartbeat=setInterval(()=>{if(socket.readyState===WebSocket.OPEN)socket.send('ping');},30000);
      };
      socket.onmessage=event=>{
        try{if(JSON.parse(event.data).type==='booking_changed')refreshRef.current?.();}
        catch{setError('Received an invalid live update from the service.');}
      };
      socket.onclose=()=>{
        setLive(false);clearInterval(heartbeat);
        if(!closed){retryTimer=setTimeout(connect,retryDelay);retryDelay=Math.min(retryDelay*2,30000);}
      };
      socket.onerror=()=>socket.close();
    };
    connect();
    const fallback=setInterval(()=>refreshRef.current?.(),30000);
    return ()=>{
      closed=true;clearTimeout(retryTimer);clearInterval(heartbeat);clearInterval(fallback);
      socket?.close();version.current++;
    };
  },[]);

  const loadStaff=useCallback(async()=>{
    try{setStaff(await api('/users'));setError('');}
    catch(e){setError(e.message);}
  },[]);
  useEffect(()=>{if(tab==='Staff')loadStaff();},[tab,loadStaff]);

  async function submitBooking(e){
    e.preventDefault();
    if(!selection||!guest.trim()||busy)return;
    setBusy(true);setNotice('');
    try{
      const b=await api('/bookings',{method:'POST',body:JSON.stringify({room_id:selection.id,guest_name:guest,...bookingWindow(bookingType,start,end,checkInTime,checkOutTime),channel})});
      setNotice({kind:'good',text:'Booking #'+b.id+' confirmed for room '+selection.room_number+'.'});
      setSelection(null);setGuest('');
      refresh();
    }catch(e){setNotice({kind:'bad',text:e.message});if(e.status===409)setSelection(null);}
    finally{setBusy(false);}
  }

  async function cancelBooking(booking){
    if(busy||!window.confirm('Cancel booking #'+booking.id+'? This releases its room dates.'))return;
    setBusy(true);setNotice('');
    try{await api('/bookings/'+booking.id+'/cancel',{method:'PATCH'});setNotice({kind:'good',text:'Booking #'+booking.id+' cancelled.'});refresh();}
    catch(e){setNotice({kind:'bad',text:e.message});}
    finally{setBusy(false);}
  }

  function applyBookingFilters(event){
    event.preventDefault();
    setAppliedBookingFilters({...bookingFilters});
  }

  function resetBookingFilters(){
    const empty={stay_start:'',stay_end:'',channel:'',status:'',search:''};
    setBookingFilters(empty);
    setAppliedBookingFilters(empty);
  }

  async function simulateChannelRace(){
    const room=rooms.find(item=>String(item.id)===simulationRoom&&item.available);
    if(!room||!valid||busy)return;
    if(!window.confirm('Send simultaneous demo booking requests from Website, Front desk and Travel site? One confirmed demo booking may remain in history; cancel it there to release the room.'))return;
    setBusy(true);setSimulationResults([]);
    const results=await Promise.all(Object.entries(channels).map(async([source,label])=>{
      try{
        const booking=await api('/bookings',{method:'POST',body:JSON.stringify({
          room_id:room.id,
          guest_name:'Demo '+label+' Guest',
          ...bookingWindow(bookingType,start,end,checkInTime,checkOutTime),
          channel:source
        })});
        return {source:label,status:'confirmed',bookingId:booking.id};
      }catch(e){
        return {source:label,status:e.status===409?'conflict':'error',message:e.message};
      }
    }));
    setSimulationResults(results);
    setBusy(false);
    refresh();
  }

  async function createStaff(e){
    e.preventDefault();setBusy(true);setNotice('');
    try{
      await api('/users',{method:'POST',body:JSON.stringify({username:staffUsername,password:staffPassword,role:'receptionist'})});
      setNotice({kind:'good',text:'Receptionist account created.'});
      setStaffUsername('');setStaffPassword('');await loadStaff();
    }catch(e){setNotice({kind:'bad',text:e.message});}
    finally{setBusy(false);}
  }

  async function changeAdminPassword(e){
    e.preventDefault();
    if(newAdminPassword!==confirmAdminPassword){
      setNotice({kind:'bad',text:'The new passwords do not match.'});
      return;
    }
    setBusy(true);setNotice('');
    try{
      await api('/auth/change-password',{method:'POST',body:JSON.stringify({
        current_password:currentAdminPassword,
        new_password:newAdminPassword
      })});
      setNotice({kind:'good',text:'Your password has been changed. Other active sessions were signed out.'});
      setCurrentAdminPassword('');setNewAdminPassword('');setConfirmAdminPassword('');
    }catch(e){setNotice({kind:'bad',text:e.message});}
    finally{setBusy(false);}
  }

  async function logout(){
    try{await api('/auth/logout',{method:'POST'});onLogout();}
    catch(e){setError(e.message);}
  }

  const count=rooms.filter(r=>r.available).length;
  const confirmed=reservations.filter(r=>r.status==='confirmed').length;
  const cancelled=reservations.filter(r=>r.status==='cancelled').length;
  return <div className="shell">
    <aside>
      <div className="brand"><span className="brandmark">H</span><div>Harbor &amp; Pine<small>RESERVATIONS</small></div></div>
      <nav>
        {['Availability','Booking history',...(user.role==='admin'?['Channel demo','Staff']:[])].map(t=><button key={t} className={tab===t?'nav active':'nav'} onClick={()=>{setTab(t);setNotice('');setSelection(null);}}>{t==='Availability'?'▦':t==='Staff'?'♙':t==='Channel demo'?'⇄':'≡'} <span>{t==='Staff'?'Staff access':t==='Channel demo'?'Channel demo':t}</span></button>)}
      </nav>
      <div className="asidebottom"><span className={'dot '+(live?'online':'')}/>{live?'Live updates connected':'Live updates reconnecting'}<small>{user.username} · {user.role}</small><button className="logout" onClick={logout}>Sign out</button></div>
    </aside>
    <main>
      <header><div><div className="eyebrow">CENTRAL RESERVATIONS</div><h1>{tab==='Availability'?'Room availability':tab==='Staff'?'Staff access':tab==='Channel demo'?'Channel simulator':'Booking history'}</h1><p>Harbor &amp; Pine Hotel · All channels, one inventory</p></div>{tab==='Availability'&&<div className="channel"><label htmlFor="channel">Channel for new booking</label><select id="channel" value={channel} onChange={e=>setChannel(e.target.value)}>{Object.entries(channels).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></div>}</header>
      {error&&<div className="alert bad" role="alert">{error}<button onClick={()=>{setError('');if(tab==='Staff')loadStaff();else refresh();}}>Retry</button></div>}
      {notice&&<div className={'alert '+notice.kind} role="status">{notice.text}<button onClick={()=>setNotice('')}>Dismiss</button></div>}
      {tab==='Staff'?<section className="staff-layout">
        <section className="panel staff-form"><h2>Create receptionist account</h2><p>Choose a unique username and a password with at least 8 characters.</p>
          <form onSubmit={createStaff}><label htmlFor="staff-username">Username</label><input id="staff-username" autoComplete="off" required minLength="3" maxLength="64" pattern="[a-zA-Z0-9_.-]+" value={staffUsername} onChange={e=>setStaffUsername(e.target.value)}/><PasswordField id="staff-password" label="Temporary password" autoComplete="new-password" minLength={8} value={staffPassword} onChange={e=>setStaffPassword(e.target.value)}/><button className="primary" disabled={busy}>Create account</button></form>
        </section>
        <section className="panel staff-list"><div className="section-title"><h2>Staff accounts</h2><button className="secondary" onClick={loadStaff}>Refresh</button></div>
          <div className="table-wrap"><table><thead><tr><th>Username</th><th>Role</th><th>Created</th></tr></thead><tbody>{staff.map(member=><tr key={member.id}><td>{member.username}</td><td><span className="pill available">{member.role}</span></td><td>{new Date(member.created_at).toLocaleDateString()}</td></tr>)}</tbody></table></div>
        </section>
        <section className="panel staff-form"><h2>Change your password</h2><p>Choose a new password with at least 8 characters. Your current session stays signed in.</p>
          <form onSubmit={changeAdminPassword}>
            <PasswordField id="current-admin-password" label="Current password" autoComplete="current-password" value={currentAdminPassword} onChange={e=>setCurrentAdminPassword(e.target.value)}/>
            <PasswordField id="new-admin-password" label="New password" autoComplete="new-password" minLength={8} value={newAdminPassword} onChange={e=>setNewAdminPassword(e.target.value)}/>
            <PasswordField id="confirm-admin-password" label="Confirm new password" autoComplete="new-password" minLength={8} value={confirmAdminPassword} onChange={e=>setConfirmAdminPassword(e.target.value)}/>
            <button className="primary" disabled={busy}>Change password</button>
          </form>
        </section>
      </section>:tab==='Channel demo'?<section className="panel simulator">
        <div className="simulator-intro"><span className="eyebrow">SHARED INVENTORY DEMO</span><h2>Three channels, one room</h2><p>Send simultaneous booking attempts through the same API. The database should confirm at most one booking and reject conflicting attempts.</p></div>
        <div className="simulator-fields">
          <div><label htmlFor="sim-booking-type">Booking type</label><select id="sim-booking-type" value={bookingType} onChange={e=>{const type=e.target.value;setBookingType(type);setEnd(type==='day_use'?start:nextDate(start));setCheckInTime('09:00');setCheckOutTime('10:00');}}><option value="overnight">Overnight stay</option><option value="day_use">Day use (09:00–17:00)</option></select></div>
          {bookingType==='day_use'?<>
            <div><label htmlFor="sim-day-date">Date</label><input id="sim-day-date" type="date" value={start} onChange={e=>{setStart(e.target.value);setEnd(e.target.value);}}/></div>
            <div><label htmlFor="sim-day-start">Start time</label><input id="sim-day-start" type="time" min="09:00" max="16:00" step="900" value={checkInTime} onChange={e=>setCheckInTime(e.target.value)}/></div>
            <div><label htmlFor="sim-day-end">End time</label><input id="sim-day-end" type="time" min={timeAfter(checkInTime,60)} max="17:00" step="900" value={checkOutTime} onChange={e=>setCheckOutTime(e.target.value)}/></div>
          </>:<>
            <div><label htmlFor="sim-start">Check-in</label><input id="sim-start" type="date" value={start} onChange={e=>setStart(e.target.value)}/></div>
            <div><label htmlFor="sim-end">Check-out</label><input id="sim-end" type="date" min={start} value={end} onChange={e=>setEnd(e.target.value)}/></div>
          </>}
          <div><label htmlFor="sim-room">Room all channels request</label><select id="sim-room" value={simulationRoom} onChange={e=>setSimulationRoom(e.target.value)} disabled={!rooms.some(room=>room.available)}>{rooms.filter(room=>room.available).map(room=><option key={room.id} value={String(room.id)}>Room {room.room_number} · {room.room_type}</option>)}</select></div>
        </div>
        <div className="simulator-action"><span className={'dot '+(live?'online':'')}/>{live?'Live updates connected':'Waiting for live connection'}<button className="primary" disabled={busy||!valid||!simulationRoom||!live} onClick={simulateChannelRace}>{busy?'Sending requests…':'Run simultaneous channel test'}</button></div>
        {!valid&&<p className="simulator-warning">Check-out must be after check-in.</p>}
        {!rooms.some(room=>room.available)&&lastUpdate&&<p className="simulator-warning">No rooms are available for these dates. Choose another date range to run the test.</p>}
        {simulationResults.length>0&&<div className="simulation-results" aria-live="polite">
          <h3>Results from this run</h3>
          <ul>{simulationResults.map(result=><li key={result.source}><strong>{result.source}</strong><span className={'pill '+(result.status==='confirmed'?'available':'unavailable')}>{result.status==='confirmed'?'Confirmed · booking #'+result.bookingId:result.status==='conflict'?'Rejected · room already taken':'Error'}</span>{result.message&&<small>{result.message}</small>}</li>)}</ul>
          <p>Other signed-in screens receive the room availability change immediately. The confirmed demo booking appears in Booking history and can be cancelled there.</p>
        </div>}
      </section>:<>
        <div className="stats">
          {tab==='Availability'?<>
            <div><span>Rooms in inventory</span><strong>{lastUpdate?rooms.length:'—'}</strong></div>
            <div><span>Available for selected stay</span><strong className="green">{lastUpdate?count:'—'}</strong></div>
            <div><span>Confirmed in recent bookings</span><strong>{lastUpdate?confirmed:'—'}</strong></div>
          </>:<>
            <div><span>Matching bookings</span><strong>{lastUpdate?reservations.length:'—'}</strong></div>
            <div><span>Confirmed</span><strong className="green">{lastUpdate?confirmed:'—'}</strong></div>
            <div><span>Cancelled</span><strong>{lastUpdate?cancelled:'—'}</strong></div>
          </>}
        </div>
        {tab==='Availability'?<>
          <section className="panel filters">
            <div><label htmlFor="staff-booking-type">Booking type</label><select id="staff-booking-type" value={bookingType} onChange={e=>{const type=e.target.value;setBookingType(type);setEnd(type==='day_use'?start:nextDate(start));setCheckInTime('09:00');setCheckOutTime('10:00');}}><option value="overnight">Overnight stay</option><option value="day_use">Day use (09:00–17:00)</option></select></div>
            {bookingType==='day_use'?<>
              <div><label htmlFor="staff-day-date">Date</label><input id="staff-day-date" type="date" value={start} onChange={e=>{setStart(e.target.value);setEnd(e.target.value);}}/></div>
              <div><label htmlFor="staff-day-start">Start time</label><input id="staff-day-start" type="time" min="09:00" max="16:00" step="900" value={checkInTime} onChange={e=>setCheckInTime(e.target.value)}/></div>
              <div><label htmlFor="staff-day-end">End time</label><input id="staff-day-end" type="time" min={timeAfter(checkInTime,60)} max="17:00" step="900" value={checkOutTime} onChange={e=>setCheckOutTime(e.target.value)}/></div>
            </>:<>
              <div><label htmlFor="start">Check-in</label><input id="start" type="date" value={start} onChange={e=>setStart(e.target.value)}/></div>
              <div><label htmlFor="end">Check-out</label><input id="end" type="date" min={start} value={end} onChange={e=>setEnd(e.target.value)}/></div>
            </>}
            <div className="refresh"><span>{lastUpdate?'Updated '+lastUpdate.toLocaleTimeString():live?'Waiting for availability':'Connecting to service'}</span><button className="secondary" onClick={refresh} disabled={!valid}>Refresh</button></div>
          </section>
          <div className="section-title"><h2>Select a room</h2><span>{live?'Updates pushed instantly':'Automatic refresh every 30 seconds while reconnecting'}</span></div>
          {loading&&<p className="muted">Loading room availability…</p>}
          <div className="room-grid">{rooms.map(r=><article className="room panel" key={r.id}>
            <div className="room-top"><span className="room-num">ROOM {r.room_number}</span><span className={'pill '+(r.available?'available':'unavailable')}>{r.available?'Available':'Booked'}</span></div>
            <h3>{r.room_type}</h3><p>Up to {r.capacity} guests · {r.hotel_name}</p><div className="room-bottom"><div><strong>{money(r.nightly_rate)}</strong><small> {rateLabel(bookingType)}</small></div><button className="primary" disabled={!r.available||busy} onClick={()=>{setSelection(r);setGuest('');setNotice('');}}>Book room</button></div>
          </article>)}</div>
          {!loading&&!rooms.length&&!error&&<p>No rooms in inventory.</p>}
        </>:<section className="panel history">
          <div className="section-title"><h2>Reservations</h2><button className="secondary" onClick={refresh}>Refresh</button></div>
          <form className="booking-filters" onSubmit={applyBookingFilters}>
            <div><label htmlFor="filter-start">Stay overlaps from</label><input id="filter-start" type="date" value={bookingFilters.stay_start} onChange={e=>setBookingFilters({...bookingFilters,stay_start:e.target.value})}/></div>
            <div><label htmlFor="filter-end">Until (exclusive)</label><input id="filter-end" type="date" min={bookingFilters.stay_start||undefined} value={bookingFilters.stay_end} onChange={e=>setBookingFilters({...bookingFilters,stay_end:e.target.value})}/></div>
            <div><label htmlFor="filter-channel">Booking channel</label><select id="filter-channel" value={bookingFilters.channel} onChange={e=>setBookingFilters({...bookingFilters,channel:e.target.value})}><option value="">All channels</option>{Object.entries(channels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></div>
            <div><label htmlFor="filter-status">Status</label><select id="filter-status" value={bookingFilters.status} onChange={e=>setBookingFilters({...bookingFilters,status:e.target.value})}><option value="">All statuses</option><option value="confirmed">Confirmed</option><option value="cancelled">Cancelled</option></select></div>
            <div className="booking-search"><label htmlFor="filter-search">Guest or booking number</label><input id="filter-search" type="search" placeholder="Search reservations" value={bookingFilters.search} onChange={e=>setBookingFilters({...bookingFilters,search:e.target.value})}/></div>
            <div className="booking-filter-actions"><button className="primary" type="submit" disabled={Boolean(bookingFilters.stay_start&&bookingFilters.stay_end&&bookingFilters.stay_end<=bookingFilters.stay_start)}>Apply filters</button><button className="secondary" type="button" onClick={resetBookingFilters}>Reset</button></div>
          </form>
          <div className="table-wrap"><table><thead><tr><th>Booking</th><th>Guest / room</th><th>Stay</th><th>Channel</th><th>Status</th><th>Action</th></tr></thead><tbody>{reservations.map(b=><tr key={b.id}><td>#{b.id}</td><td>{b.guest_name}<small>Room {b.room_number}</small></td><td>{stayLabel(b)}</td><td>{channels[b.channel]}</td><td><span className={'pill '+(b.status==='confirmed'?'available':'unavailable')}>{b.status}</span></td><td>{b.status==='confirmed'&&<button className="secondary" disabled={busy} onClick={()=>cancelBooking(b)}>Cancel</button>}</td></tr>)}</tbody></table></div>
          {!reservations.length&&<p className="muted">No bookings match these filters.</p>}</section>}
      </>}
      <p className="footnote">Availability is indicative until confirmed by the database. The database prevents overlapping confirmed bookings.</p>
    </main>
    {selection&&<div className="overlay" onClick={()=>!busy&&setSelection(null)}><section className="modal panel" role="dialog" aria-modal="true" aria-labelledby="reserve-title" onClick={e=>e.stopPropagation()}>
      <div className="section-title"><h2 id="reserve-title">Reserve room {selection.room_number}</h2><button className="secondary" disabled={busy} onClick={()=>setSelection(null)}>Close</button></div>
      <p>{selection.room_type} · {money(selection.nightly_rate)} {rateLabel(bookingType)}</p>
      <form onSubmit={submitBooking}><label htmlFor="guest">Guest name</label><input id="guest" autoFocus required maxLength="120" value={guest} onChange={e=>setGuest(e.target.value)} placeholder="Enter guest name"/><div className="summary"><div>{bookingType==='day_use'?'Day use':'Check-in'} <strong>{bookingType==='day_use'?`${start} ${checkInTime}`:start}</strong></div><div>{bookingType==='day_use'?'End time':'Check-out'} <strong>{bookingType==='day_use'?checkOutTime:end}</strong></div><div>Channel <strong>{channels[channel]}</strong></div></div><button className="primary full" disabled={busy||!guest.trim()||!valid}>{busy?'Confirming…':'Confirm booking'}</button></form>
    </section></div>}
  </div>;
}

createRoot(document.getElementById('root')).render(<App/>);
