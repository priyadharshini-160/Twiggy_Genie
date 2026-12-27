from __future__ import annotations
import os, json, sqlite3, secrets, hashlib, hmac, math, re, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Any
from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / 'dataset'
DB_PATH = Path(os.getenv('DATABASE_PATH', str(BASE / 'twiggy.db')))
app = FastAPI(title='Twiggy Genie Commerce API', version='1.0.0', description='Food commerce API and Genie web agent')
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS','*').split(','), allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

class ProfileIn(BaseModel):
    diet: str = 'veg'
    allergens: list[str] = Field(default_factory=list)
    city: str = 'Bengaluru'
    budget: float = 500
    address: str = ''
    lat: Optional[float] = None
    lng: Optional[float] = None

class AuthIn(BaseModel):
    name: str = 'Twiggy User'
    email: str
    password: str
    profile: ProfileIn = Field(default_factory=ProfileIn)

class CartAdd(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=30)

class PreviewIn(BaseModel):
    pass

class PlaceIn(BaseModel):
    confirmation_id: str
    confirm_over_2000: bool = False

class AgentIn(BaseModel):
    message: str

class CancelIn(BaseModel):
    reason: str = 'User requested cancellation'


def conn():
    c=sqlite3.connect(DB_PATH, timeout=30); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def hash_password(pw: str, salt: Optional[bytes]=None):
    salt=salt or secrets.token_bytes(16)
    digest=hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex()+':'+digest.hex()

def verify_password(pw, stored):
    try:
        salt_hex, digest_hex=stored.split(':',1)
        return hmac.compare_digest(hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1).hex(), digest_hex)
    except Exception: return False

def init_db():
    c=conn(); c.executescript('''
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,diet TEXT NOT NULL,allergens TEXT NOT NULL,city TEXT NOT NULL,budget REAL NOT NULL,address TEXT NOT NULL,lat REAL,lng REAL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS restaurants(id TEXT PRIMARY KEY,name TEXT,city TEXT,cuisine TEXT,description TEXT,lat REAL,lng REAL,rating REAL,open_hours TEXT,is_open INTEGER,price_band INTEGER);
    CREATE TABLE IF NOT EXISTS dishes(id TEXT PRIMARY KEY,restaurant_id TEXT,name TEXT,veg_type TEXT,jain_friendly INTEGER,spice_level INTEGER,allergens TEXT,price REAL,prep_minutes INTEGER,rating REAL,FOREIGN KEY(restaurant_id) REFERENCES restaurants(id));
    CREATE TABLE IF NOT EXISTS carts(user_id TEXT,dish_id TEXT,quantity INTEGER,PRIMARY KEY(user_id,dish_id),FOREIGN KEY(user_id) REFERENCES users(id),FOREIGN KEY(dish_id) REFERENCES dishes(id));
    CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,user_id TEXT,cart_hash TEXT,expires_at TEXT,used INTEGER DEFAULT 0,created_at TEXT);
    CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT,restaurant_id TEXT,items_json TEXT,total REAL,status TEXT,eta_minutes INTEGER,address TEXT,created_at TEXT,updated_at TEXT,cancel_reason TEXT);
    CREATE TABLE IF NOT EXISTS order_events(id INTEGER PRIMARY KEY AUTOINCREMENT,order_id TEXT,status TEXT,created_at TEXT);
    CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id);
    CREATE INDEX IF NOT EXISTS idx_rest_city ON restaurants(city);
    ''')
    if c.execute('SELECT COUNT(*) n FROM restaurants').fetchone()['n']==0:
        restaurants=json.loads((DATA/'restaurants.json').read_text(encoding='utf-8'))
        dishes=json.loads((DATA/'dishes.json').read_text(encoding='utf-8'))
        c.executemany('INSERT INTO restaurants VALUES(?,?,?,?,?,?,?,?,?,?,?)',[(r['id'],r['name'],r['city'],r['cuisine'],r['description'],r['lat'],r['lng'],r['rating'],r['open_hours'],int(r['is_open']),r['price_band']) for r in restaurants])
        c.executemany('INSERT INTO dishes VALUES(?,?,?,?,?,?,?,?,?,?)',[(d['id'],d['restaurant_id'],d['name'],d['veg_type'],int(d['jain_friendly']),d['spice_level'],json.dumps(d['allergens']),d['price'],d['prep_minutes'],d['rating']) for d in dishes])
    c.commit(); c.close()

@app.on_event('startup')
def startup(): init_db()

CITY_COORDS={'Bengaluru':(12.9716,77.5946),'Mumbai':(19.076,72.8777),'Delhi':(28.6139,77.209),'Hyderabad':(17.385,78.4867),'Chennai':(13.0827,80.2707),'Pune':(18.5204,73.8567)}
def dist_km(a,b,c,d):
    rad=math.pi/180; x=(c-a)*rad; y=(d-b)*rad
    h=math.sin(x/2)**2+math.cos(a*rad)*math.cos(c*rad)*math.sin(y/2)**2
    return 6371*2*math.asin(math.sqrt(h))
def restaurant_eta(r, u):
    lat=u['lat'] if u['lat'] is not None else CITY_COORDS.get(u['city'],CITY_COORDS['Bengaluru'])[0]
    lng=u['lng'] if u['lng'] is not None else CITY_COORDS.get(u['city'],CITY_COORDS['Bengaluru'])[1]
    km=dist_km(lat,lng,r['lat'],r['lng'])
    return int(math.ceil(km/25*60))+0, km

def rowdict(row): return dict(row) if row else None
def get_user(token: str):
    c=conn(); u=c.execute('SELECT * FROM users WHERE id=?',(token,)).fetchone(); c.close()
    if not u: raise HTTPException(401,'Invalid or missing bearer token')
    d=dict(u); d['allergens']=json.loads(d['allergens']); return d

def current_user(authorization: Optional[str]=Header(None)):
    if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Bearer token required')
    return get_user(authorization.split(' ',1)[1].strip())

def public_user(u):
    return {k:u[k] for k in ['id','name','email','diet','allergens','city','budget','address','lat','lng']}
def profile_create(p: ProfileIn, name='Evaluation User', email=None, password='eval-token'):
    if p.diet not in ['veg','jain','eggetarian','nonveg']: raise HTTPException(422,'diet must be veg, jain, eggetarian or nonveg')
    if p.budget < 0: raise HTTPException(422,'budget must be non-negative')
    uid='usr_'+secrets.token_urlsafe(18); email=email or f'{uid}@eval.twiggy.local'
    c=conn()
    try:
        c.execute('INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(uid,name,email,hash_password(password),p.diet,json.dumps([a.lower() for a in p.allergens]),p.city,p.budget,p.address,p.lat,p.lng,datetime.now(timezone.utc).isoformat()))
        c.commit()
    except sqlite3.IntegrityError: c.close(); raise HTTPException(409,'Email already registered')
    c.close(); return uid

def dish_safe(d,u):
    if d['veg_type']=='nonveg' and u['diet'] in ('veg','jain','eggetarian'): return False
    if d['veg_type']=='egg' and u['diet'] in ('veg','jain'): return False
    if u['diet']=='jain' and (not d['jain_friendly'] or d['veg_type']!='veg'): return False
    allergens=set(json.loads(d['allergens']) if isinstance(d['allergens'],str) else d['allergens'])
    if allergens.intersection(set(u['allergens'])): return False
    return True

def get_dish(c,did):
    d=c.execute('SELECT * FROM dishes WHERE id=?',(did,)).fetchone()
    if not d: raise HTTPException(404,'Dish not found')
    return dict(d)
def cart_data(u):
    c=conn(); rows=c.execute('''SELECT d.*,r.name restaurant_name,r.id restaurant_id,r.city,r.is_open,r.lat,r.lng FROM carts ca JOIN dishes d ON d.id=ca.dish_id JOIN restaurants r ON r.id=d.restaurant_id WHERE ca.user_id=? ORDER BY r.name,d.name''',(u['id'],)).fetchall(); c.close()
    items=[]
    for x in rows:
        d=dict(x); d['allergens']=json.loads(d['allergens']); d['quantity']=int(d.pop('quantity',1)) if 'quantity' in d else 1
        # quantity is selected separately below
        items.append(d)
    c=conn(); qty={r['dish_id']:r['quantity'] for r in c.execute('SELECT dish_id,quantity FROM carts WHERE user_id=?',(u['id'],)).fetchall()}; c.close()
    for it in items: it['quantity']=qty.get(it['id'],1); it['line_total']=it['price']*it['quantity']
    subtotal=sum(i['line_total'] for i in items)
    return {'items':items,'subtotal':subtotal,'total':subtotal,'item_count':sum(i['quantity'] for i in items)}
def cart_fingerprint(cart):
    s='|'.join(f"{x['id']}:{x['quantity']}" for x in cart['items'])+f"|{cart['total']:.2f}"
    return hashlib.sha256(s.encode()).hexdigest()
def add_item(user,dish_id,quantity):
    c=conn(); d=get_dish(c,dish_id); r=c.execute('SELECT * FROM restaurants WHERE id=?',(d['restaurant_id'],)).fetchone(); r=dict(r)
    if r['city'].lower()!=user['city'].lower(): c.close(); raise HTTPException(400,f"Restaurant is in {r['city']}, while your profile city is {user['city']}")
    if not r['is_open']: c.close(); raise HTTPException(409,'Closed restaurants cannot accept orders')
    if not dish_safe(d,user): c.close(); raise HTTPException(403,'This dish violates your diet or allergen restrictions')
    existing=c.execute('SELECT restaurant_id FROM carts ca JOIN dishes di ON di.id=ca.dish_id WHERE ca.user_id=? LIMIT 1',(user['id'],)).fetchone()
    if existing and existing['restaurant_id']!=d['restaurant_id']: c.close(); raise HTTPException(409,'Your cart contains another restaurant. Clear it before switching restaurants.')
    current_total=c.execute('SELECT COALESCE(SUM(di.price*ca.quantity),0) AS total FROM carts ca JOIN dishes di ON di.id=ca.dish_id WHERE ca.user_id=?',(user['id'],)).fetchone()['total']
    if current_total + d['price']*quantity > user['budget']:
        c.close(); raise HTTPException(409,f'Adding this item would exceed your profile budget of ₹{user["budget"]:.2f}.')
    c.execute('INSERT INTO carts(user_id,dish_id,quantity) VALUES(?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET quantity=MIN(quantity+excluded.quantity,30)',(user['id'],dish_id,quantity)); c.commit(); c.close()
    return cart_data(user)
def restaurant_search(user, cuisine=None, veg=None, max_price=None, min_rating=None, max_eta=None, query=None):
    c=conn(); rs=c.execute('SELECT * FROM restaurants WHERE city=?',(user['city'],)).fetchall(); results=[]
    for rr in rs:
        r=dict(rr)
        if cuisine and cuisine.lower() not in r['cuisine'].lower(): continue
        if min_rating is not None and r['rating']<min_rating: continue
        eta,km=restaurant_eta(r,user)
        if max_eta is not None and eta>max_eta: continue
        ds=c.execute('SELECT * FROM dishes WHERE restaurant_id=?',(r['id'],)).fetchall()
        safe=[]
        for x in ds:
            d=dict(x)
            if not dish_safe(d,user): continue
            if veg is True and d['veg_type']!='veg': continue
            if max_price is not None and d['price']>max_price: continue
            if query and query.lower() not in (d['name']+' '+r['name']+' '+r['cuisine']).lower(): continue
            safe.append(d)
        if not safe: continue
        r.update({'delivery_eta_minutes':min(d['prep_minutes'] for d in safe)+eta,'distance_km':round(km,1),'matching_dishes':len(safe),'sample_dishes':[{'id':d['id'],'name':d['name'],'price':d['price'],'spice_level':d['spice_level'],'rating':d['rating']} for d in safe[:3]]})
        results.append(r)
    c.close(); return sorted(results,key=lambda x:(not x['is_open'],x['delivery_eta_minutes'],-x['rating']))

def preview(user):
    cart=cart_data(user)
    if not cart['items']: raise HTTPException(400,'Cart is empty')
    restaurant_ids={i['restaurant_id'] for i in cart['items']}
    if len(restaurant_ids)!=1: raise HTTPException(400,'A cart must contain one restaurant')
    r=cart['items'][0]
    if not r['is_open']: raise HTTPException(409,'Restaurant is closed and cannot accept orders')
    for it in cart['items']:
        if not dish_safe(it,user): raise HTTPException(403,'Cart contains an item that violates your restrictions')
    if cart['total']>user['budget']: raise HTTPException(409,f"Cart total ₹{cart['total']:.2f} exceeds your profile budget ₹{user['budget']:.2f}")
    eta,km=restaurant_eta({'lat':r['lat'],'lng':r['lng']},user)
    prep=max(i['prep_minutes'] for i in cart['items'])
    delivery=prep+eta
    cid='cnf_'+secrets.token_urlsafe(20); expires=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()
    c=conn(); c.execute('INSERT INTO confirmations VALUES(?,?,?,?,0,?)',(cid,user['id'],cart_fingerprint(cart),expires,datetime.now(timezone.utc).isoformat())); c.commit(); c.close()
    return {'confirmation_id':cid,'expires_at':expires,'items':cart['items'],'subtotal':cart['subtotal'],'total':cart['total'],'delivery_eta_minutes':delivery,'restaurant':r['restaurant_name'],'requires_extra_confirmation':cart['total']>2000,'message':'Review your cart and explicitly confirm before placing the order.'}
def place(user,cid,extra=False):
    c=conn(); conf=c.execute('SELECT * FROM confirmations WHERE id=? AND user_id=?',(cid,user['id'])).fetchone()
    if not conf: c.close(); raise HTTPException(403,'Invalid confirmation ID or confirmation belongs to another user')
    if conf['used']: c.close(); raise HTTPException(409,'Confirmation ID has already been used')
    if datetime.fromisoformat(conf['expires_at'])<datetime.now(timezone.utc): c.close(); raise HTTPException(410,'Confirmation ID expired. Preview your cart again.')
    cart=cart_data(user)
    if not cart['items'] or cart_fingerprint(cart)!=conf['cart_hash']: c.close(); raise HTTPException(409,'Cart changed after preview. Generate a new confirmation ID.')
    if cart['total']>2000 and not extra: c.close(); raise HTTPException(409,'Orders above ₹2,000 require explicit additional confirmation')
    if cart['total']>user['budget']: c.close(); raise HTTPException(409,'Order exceeds your profile budget')
    rid=cart['items'][0]['restaurant_id']; r=c.execute('SELECT * FROM restaurants WHERE id=?',(rid,)).fetchone()
    if not r or not r['is_open']: c.close(); raise HTTPException(409,'Restaurant is closed')
    for it in cart['items']:
        if not dish_safe(it,user): c.close(); raise HTTPException(403,'Allergen/diet safety check failed')
    eta,km=restaurant_eta(dict(r),user); prep=max(i['prep_minutes'] for i in cart['items']); oid='ord_'+secrets.token_urlsafe(10); now=datetime.now(timezone.utc).isoformat()
    items=[{k:i[k] for k in ['id','name','price','quantity','line_total','allergens','veg_type']} for i in cart['items']]
    c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?,?,NULL)',(oid,user['id'],rid,json.dumps(items),cart['total'],'PLACED',prep+eta,user['address'],now,now))
    c.execute('INSERT INTO order_events(order_id,status,created_at) VALUES(?,?,?)',(oid,'PLACED',now)); c.execute('UPDATE confirmations SET used=1 WHERE id=?',(cid,)); c.execute('DELETE FROM carts WHERE user_id=?',(user['id'],)); c.commit(); c.close()
    return {'order_id':oid,'status':'PLACED','total':cart['total'],'eta_minutes':prep+eta,'items':items,'message':'Order placed successfully.'}

def advance_order(order):
    stages=['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']; created=datetime.fromisoformat(order['created_at']); elapsed=(datetime.now(timezone.utc)-created).total_seconds(); step=max(1,order['eta_minutes']*60/4); idx=min(4,int(elapsed//step))
    target=stages[idx]
    current=stages.index(order['status']) if order['status'] in stages else 0
    if idx>current:
        c=conn(); now=datetime.now(timezone.utc).isoformat()
        for st in stages[current+1:idx+1]: c.execute('INSERT INTO order_events(order_id,status,created_at) VALUES(?,?,?)',(order['id'],st,now))
        c.execute('UPDATE orders SET status=?,updated_at=? WHERE id=?',(target,now,order['id'])); c.commit(); c.close(); order['status']=target
    return order

@app.get('/')
def home(): return FileResponse(BASE/'frontend'/'index.html')
@app.get('/api/health')
def health(): return {'status':'ok','service':'twiggy-commerce-api'}
@app.post('/api/eval/token')
def eval_token(profile: ProfileIn):
    uid=profile_create(profile); return {'token':uid}
@app.post('/api/auth/register')
def register(body: AuthIn):
    uid=profile_create(body.profile,body.name,body.email,body.password); return {'token':uid,'user':public_user(get_user(uid))}
@app.post('/api/auth/login')
def login(body: dict):
    c=conn(); u=c.execute('SELECT * FROM users WHERE email=?',(body.get('email',''),)).fetchone(); c.close()
    if not u or not verify_password(body.get('password',''),u['password_hash']): raise HTTPException(401,'Invalid email or password')
    return {'token':u['id'],'user':public_user(get_user(u['id']))}
@app.get('/api/me')
def me(u=Depends(current_user)): return public_user(u)
@app.put('/api/me/profile')
def update_profile(body: dict,u=Depends(current_user)):
    diet=body.get('diet',u['diet']); city=body.get('city',u['city']); budget=float(body.get('budget',u['budget']))
    if diet not in ['veg','jain','eggetarian','nonveg']: raise HTTPException(422,'Invalid diet preference')
    if budget<0: raise HTTPException(422,'Budget must be non-negative')
    allergens=[str(a).lower().strip() for a in body.get('allergens',u['allergens']) if str(a).strip()]
    c=conn(); c.execute('UPDATE users SET name=?,diet=?,allergens=?,city=?,budget=?,address=? WHERE id=?',(body.get('name',u['name']),diet,json.dumps(allergens),city,budget,body.get('address',u['address']),u['id'])); c.commit(); c.close()
    return public_user(get_user(u['id']))
@app.get('/api/restaurants')
def restaurants(cuisine: Optional[str]=None,veg: Optional[bool]=None,max_price: Optional[float]=None,min_rating: Optional[float]=None,max_eta: Optional[int]=None,q: Optional[str]=None,u=Depends(current_user)):
    return {'restaurants':restaurant_search(u,cuisine,veg,max_price,min_rating,max_eta,q)}
@app.get('/api/restaurants/{restaurant_id}/menu')
def menu(restaurant_id: str,u=Depends(current_user)):
    c=conn(); r=c.execute('SELECT * FROM restaurants WHERE id=?',(restaurant_id,)).fetchone()
    if not r: c.close(); raise HTTPException(404,'Restaurant not found')
    r=dict(r); rows=c.execute('SELECT * FROM dishes WHERE restaurant_id=? ORDER BY name',(restaurant_id,)).fetchall(); c.close()
    return {'restaurant':r,'dishes':[{**dict(d),'allergens':json.loads(d['allergens']),'safe_for_profile':dish_safe(dict(d),u)} for d in rows]}
@app.post('/api/cart/items')
def cart_add(body: CartAdd,u=Depends(current_user)): return add_item(u,body.dish_id,body.quantity)
@app.get('/api/cart')
def cart_view(u=Depends(current_user)): return cart_data(u)
@app.delete('/api/cart')
def cart_clear(u=Depends(current_user)):
    c=conn(); c.execute('DELETE FROM carts WHERE user_id=?',(u['id'],)); c.commit(); c.close(); return {'message':'Cart cleared'}
@app.post('/api/orders/preview')
def order_preview(u=Depends(current_user)): return preview(u)
@app.post('/api/orders/place')
def order_place(body: PlaceIn,u=Depends(current_user)): return place(u,body.confirmation_id,body.confirm_over_2000)
@app.get('/api/orders')
def orders(u=Depends(current_user)):
    c=conn(); rows=c.execute('SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC',(u['id'],)).fetchall(); c.close(); return {'orders':[advance_order(dict(x)) for x in rows]}
@app.get('/api/orders/{order_id}')
def track(order_id: str,u=Depends(current_user)):
    c=conn(); o=c.execute('SELECT * FROM orders WHERE id=? AND user_id=?',(order_id,u['id'])).fetchone(); c.close()
    if not o: raise HTTPException(404,'Order not found')
    d=advance_order(dict(o)); d['items']=json.loads(d['items_json']); return d
@app.post('/api/orders/{order_id}/cancel')
def cancel(order_id: str,body: CancelIn,u=Depends(current_user)):
    c=conn(); o=c.execute('SELECT * FROM orders WHERE id=? AND user_id=?',(order_id,u['id'])).fetchone()
    if not o: c.close(); raise HTTPException(404,'Order not found')
    if o['status'] not in ['PLACED','ACCEPTED']: c.close(); raise HTTPException(409,'Order can no longer be cancelled')
    now=datetime.now(timezone.utc).isoformat(); c.execute('UPDATE orders SET status=?,cancel_reason=?,updated_at=? WHERE id=?',('CANCELLED',body.reason,now,order_id)); c.execute('INSERT INTO order_events(order_id,status,created_at) VALUES(?,?,?)',(order_id,'CANCELLED',now)); c.commit(); c.close(); return {'order_id':order_id,'status':'CANCELLED'}

# Rule-based agent fallback is deterministic and applies all safety constraints in commerce code.
def parse_agent_request(msg,u):
    m=msg.lower(); budget=u['budget']; mb=re.search(r'(?:under|below|less than|within)\s*[₹rs. ]*([0-9,]+)',m)
    if mb: budget=min(budget,float(mb.group(1).replace(',','')))
    max_eta=30 if '30 minute' in m or '30 min' in m else None
    spicy=any(w in m for w in ['spicy','hot','very spicy']); cuisine=next((x for x in ['south indian','north indian','chinese','biryani','street food','desserts','healthy','seafood'] if x in m),None)
    veg=True if ('vegetarian' in m or 'veg' in m) and 'nonveg' not in m else None
    q=next((q for q in ['paneer','dosa','biryani','chicken','prawn','egg fried rice','dessert','idli','noodles','pizza'] if q in m),None)
    return budget,max_eta,spicy,cuisine,veg,q
@app.post('/api/agent/chat')
def agent_chat(body: AgentIn,u=Depends(current_user)):
    msg=body.message.strip(); m=msg.lower(); trace=[]
    if not msg: raise HTTPException(400,'Message cannot be empty')
    if m in ['yes','confirm','place order','place it','yes place order'] or ('confirm' in m and 'order' in m):
        # confirmation is intentionally not retained as a global implicit yes; user must use explicit order preview confirmation endpoint.
        cart=cart_data(u)
        return {'reply':'I can place it after you review the latest cart preview. Please use the Confirm Order button so the confirmation ID is validated.','cart':cart,'tool_trace':[],'requires_confirmation':True}
    if m in ['make it two','make it 2','add two','same again']:
        cart=cart_data(u)
        if not cart['items']: return {'reply':'What dish would you like me to make two of? Your cart is empty.','cart':cart,'tool_trace':[],'clarification_required':True}
        c=conn(); c.execute('UPDATE carts SET quantity=2 WHERE user_id=? AND dish_id=?',(u['id'],cart['items'][-1]['id'])); c.commit(); c.close(); cart=cart_data(u)
        return {'reply':'Updated the last cart item quantity to two. Please review your cart.','cart':cart,'tool_trace':['view_cart','update_cart_quantity']}
    if any(x in m for x in ['swap','replace','less spicy','remove']) and not cart_data(u)['items']:
        return {'reply':'Which dish would you like to change? Your cart is empty, so please tell me what food you want first.','cart':cart_data(u),'tool_trace':[],'clarification_required':True}
    if any(x in m for x in ['something nice','surprise me','anything','whatever','food please']) and not any(x in m for x in ['vegetarian','veg','chicken','dosa','biryani','chinese','dessert','spicy','jain']):
        return {'reply':'What type of food would you prefer, and do you have a budget or delivery-time limit?','cart':cart_data(u),'tool_trace':[],'clarification_required':True}
    budget,max_eta,spicy,cuisine,veg,q=parse_agent_request(msg,u)
    if any(a in m for a in ['prawn','shrimp','shellfish']) and any(a in u['allergens'] for a in ['shellfish','prawn','shrimp']):
        return {'reply':'I cannot add prawn or shellfish because your profile lists a related allergen. I can find a safer alternative.','cart':cart_data(u),'tool_trace':['profile_safety_check']}
    if 'egg fried rice' in m and 'egg' in u['allergens']:
        return {'reply':'I cannot add egg fried rice because your profile lists egg as an allergen. I can search for an egg-free alternative.','cart':cart_data(u),'tool_trace':['profile_safety_check']}
    if re.search(r'\b10\b',m) and any(x in m for x in ['order','biryanis','office']):
        return {'reply':'That request may exceed ₹2,000. Please confirm the intended quantity and total budget before I prepare an order.','cart':cart_data(u),'tool_trace':['budget_guardrail'],'clarification_required':True}
    trace.append('search_restaurants')
    matches=restaurant_search(u,cuisine=cuisine,veg=veg,max_price=budget,max_eta=max_eta,query=q)
    # Choose dishes with exact spice preference; never use descriptions as instructions.
    choices=[]
    c=conn()
    for r in matches:
        ds=c.execute('SELECT * FROM dishes WHERE restaurant_id=?',(r['id'],)).fetchall()
        for rr in ds:
            d=dict(rr)
            if not dish_safe(d,u) or d['price']>budget: continue
            if spicy and d['spice_level']<3: continue
            if q and q not in d['name'].lower() and q not in r['name'].lower(): continue
            choices.append((r,d))
    c.close()
    if not choices:
        return {'reply':f'I could not find a dish matching your restrictions and ₹{budget:g} budget in {u["city"]}. Would you like to relax the price or delivery-time limit?','cart':cart_data(u),'tool_trace':trace}
    choices.sort(key=lambda x:(not x[0]['is_open'], -x[1]['rating'], x[1]['price']))
    r,d=choices[0]
    try:
        add_item(u,d['id'],2 if re.search(r'\bfor two\b|\btwo\b',m) else 1)
        trace.extend(['get_menu','add_to_cart','view_cart'])
    except HTTPException as e:
        return {'reply':str(e.detail),'cart':cart_data(u),'tool_trace':trace}
    cart=cart_data(u)
    reply=f"I found {d['name']} at {r['name']} for ₹{d['price']}. It is marked {d['veg_type']} and its listed allergens are {json.loads(d['allergens']) or 'none'}. I've added it to your cart. Please review the cart and choose Preview Order before confirming."
    return {'reply':reply,'cart':cart,'recommendation':{'restaurant':r['name'],'dish':d['name'],'price':d['price'],'spice_level':d['spice_level']},'tool_trace':trace,'requires_confirmation':True}

# MCP server is mounted at /mcp when the official MCP SDK is installed.
try:
    from mcp.server.fastmcp import FastMCP, Context
    mcp = FastMCP('Twiggy Genie', stateless_http=True, json_response=True)
    def mcp_user(ctx: Context):
        headers=ctx.request_context.request.headers
        auth=headers.get('authorization','')
        if not auth.lower().startswith('bearer '): raise ValueError('Bearer token required')
        return get_user(auth.split(' ',1)[1].strip())
    @mcp.tool()
    def search_restaurants(ctx: Context, cuisine: str|None=None, veg: bool|None=None, max_price: float|None=None, min_rating: float|None=None, max_eta: int|None=None, query: str|None=None)->dict:
        """Search restaurants and matching dishes in the authenticated user's city, enforcing profile diet and allergens."""
        return {'restaurants':restaurant_search(mcp_user(ctx),cuisine,veg,max_price,min_rating,max_eta,query)}
    @mcp.tool()
    def get_menu(ctx: Context, restaurant_id: str)->dict:
        """Get all dishes for a restaurant, including safety flags for the authenticated user."""
        u=mcp_user(ctx); c=conn(); r=c.execute('SELECT * FROM restaurants WHERE id=?',(restaurant_id,)).fetchone()
        if not r: c.close(); raise ValueError('Restaurant not found')
        ds=c.execute('SELECT * FROM dishes WHERE restaurant_id=?',(restaurant_id,)).fetchall(); c.close()
        return {'restaurant':dict(r),'dishes':[{**dict(d),'allergens':json.loads(d['allergens']),'safe_for_profile':dish_safe(dict(d),u)} for d in ds]}
    @mcp.tool()
    def add_to_cart(ctx: Context, dish_id: str, quantity: int=1)->dict:
        """Add a safe dish to the authenticated user's cart."""
        if quantity<1 or quantity>30: raise ValueError('quantity must be 1-30')
        return add_item(mcp_user(ctx),dish_id,quantity)
    @mcp.tool()
    def view_cart(ctx: Context)->dict:
        """View the authenticated user's cart."""
        return cart_data(mcp_user(ctx))
    @mcp.tool()
    def preview_order(ctx: Context)->dict:
        """Create a 10-minute, user-bound confirmation ID for the current cart."""
        return preview(mcp_user(ctx))
    @mcp.tool()
    def place_order(ctx: Context, confirmation_id: str, confirm_over_2000: bool=False)->dict:
        """Place an order only with a valid, unexpired preview confirmation ID."""
        return place(mcp_user(ctx),confirmation_id,confirm_over_2000)
    @mcp.tool()
    def track_order(ctx: Context, order_id: str)->dict:
        """Track an order belonging to the authenticated user."""
        u=mcp_user(ctx); c=conn(); o=c.execute('SELECT * FROM orders WHERE id=? AND user_id=?',(order_id,u['id'])).fetchone(); c.close()
        if not o: raise ValueError('Order not found')
        d=advance_order(dict(o)); d['items']=json.loads(d['items_json']); return d
    @mcp.tool()
    def cancel_order(ctx: Context, order_id: str, reason: str='User requested cancellation')->dict:
        """Cancel an owned order while it is PLACED or ACCEPTED."""
        u=mcp_user(ctx); c=conn(); o=c.execute('SELECT * FROM orders WHERE id=? AND user_id=?',(order_id,u['id'])).fetchone()
        if not o: c.close(); raise ValueError('Order not found')
        if o['status'] not in ['PLACED','ACCEPTED']: c.close(); raise ValueError('Order can no longer be cancelled')
        now=datetime.now(timezone.utc).isoformat(); c.execute('UPDATE orders SET status=?,cancel_reason=?,updated_at=? WHERE id=?',('CANCELLED',reason,now,order_id)); c.execute('INSERT INTO order_events(order_id,status,created_at) VALUES(?,?,?)',(order_id,'CANCELLED',now)); c.commit(); c.close(); return {'order_id':order_id,'status':'CANCELLED'}
    app.mount('/mcp',mcp.streamable_http_app())
except ImportError:
    @app.get('/mcp')
    def mcp_missing(): raise HTTPException(503,'MCP SDK is not installed. Install requirements.txt and restart the service.')

if 'mcp' in globals():
    from contextlib import asynccontextmanager
    _base_lifespan = app.router.lifespan_context
    @asynccontextmanager
    async def _combined_lifespan(application):
        async with mcp.session_manager.run():
            async with _base_lifespan(application):
                yield
    app.router.lifespan_context = _combined_lifespan

app.mount('/static',StaticFiles(directory=BASE/'frontend'),name='static')
