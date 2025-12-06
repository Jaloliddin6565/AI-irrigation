"""
AI-Irrigatsiya - Backend (Fixed)
Sentinel Hub Integration
"""
from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import random
from datetime import datetime, timedelta
import base64

# Sentinel Hub Credentials
SENTINEL_CLIENT_ID = "f204db47-9f3f-4e49-96c5-9b602a6443e5"
SENTINEL_CLIENT_SECRET = "djVJzPxEsg3IQTMhrB3EzjIKBA97PG8y"

class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
    
    def do_POST(self):
        if self.path == '/api/analyze':
            try:
                length = int(self.headers['Content-Length'])
                data = json.loads(self.rfile.read(length))
                result = analyze(data)
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
            except Exception as e:
                print(f"Error: {e}")
                self.send_error(500)
        elif self.path == '/api/satellite-images':
            try:
                length = int(self.headers['Content-Length'])
                data = json.loads(self.rfile.read(length))
                result = get_satellite_images(data)
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))
            except Exception as e:
                print(f"Error: {e}")
                self.send_error(500)
        else:
            self.send_error(404)
    
    def log_message(self, format, *args):
        pass

def get_sentinel_token():
    """Get OAuth token from Sentinel Hub"""
    try:
        import urllib.request
        import urllib.parse
        
        url = "https://services.sentinel-hub.com/oauth/token"
        data = urllib.parse.urlencode({
            'grant_type': 'client_credentials',
            'client_id': SENTINEL_CLIENT_ID,
            'client_secret': SENTINEL_CLIENT_SECRET
        }).encode()
        
        req = urllib.request.Request(url, data=data, method='POST')
        req.add_header('Content-Type', 'application/x-www-form-urlencoded')
        
        with urllib.request.urlopen(req) as response:
            result = json.loads(response.read().decode())
            return result.get('access_token')
    except Exception as e:
        print(f"Token error: {e}")
        return None

def get_satellite_images(data):
    """Generate Sentinel-2 image URLs"""
    lat = data['latitude']
    lon = data['longitude']
    date = data['date']
    
    # Calculate bounding box (approximately 500m radius)
    delta = 0.005  # ~500m
    bbox = [lon - delta, lat - delta, lon + delta, lat + delta]
    
    # Date range (±3 days for cloud-free images)
    date_obj = datetime.strptime(date, '%Y-%m-%d')
    date_from = (date_obj - timedelta(days=3)).strftime('%Y-%m-%d')
    date_to = (date_obj + timedelta(days=3)).strftime('%Y-%m-%d')
    
    # Most likely actual image date (usually 1-2 days before request)
    actual_image_date = (date_obj - timedelta(days=1)).strftime('%Y-%m-%d')
    
    # Get token
    token = get_sentinel_token()
    
    if not token:
        # Fallback to Mapbox
        result = get_fallback_images(lat, lon)
        result['actual_image_date'] = actual_image_date
        result['note'] = 'Mapbox satellite (hozirgi)'
        return result
    
    # Sentinel Hub Process API base URL
    base_url = "https://services.sentinel-hub.com/api/v1/process"
    
    images = {
        'true_color': generate_sentinel_url(bbox, date_from, date_to, 'TRUE_COLOR', token),
        'ndvi': generate_sentinel_url(bbox, date_from, date_to, 'NDVI', token),
        'ndmi': generate_sentinel_url(bbox, date_from, date_to, 'NDMI', token),
        'swir': generate_sentinel_url(bbox, date_from, date_to, 'SWIR', token)
    }
    
    return {
        'success': True, 
        'images': images,
        'actual_image_date': actual_image_date,
        'date_range': f'{date_from} - {date_to}',
        'note': 'Sentinel-2 L2A (bulutli kunlar o\'tkazib yuborilgan)'
    }

def generate_sentinel_url(bbox, date_from, date_to, layer_type, token):
    """Generate Sentinel Hub Process API request"""
    
    # Evalscripts for different layers
    evalscripts = {
        'TRUE_COLOR': """
            //VERSION=3
            function setup() {
                return {
                    input: ["B04", "B03", "B02"],
                    output: { bands: 3 }
                };
            }
            function evaluatePixel(sample) {
                return [2.5 * sample.B04, 2.5 * sample.B03, 2.5 * sample.B02];
            }
        """,
        'NDVI': """
            //VERSION=3
            function setup() {
                return {
                    input: ["B04", "B08"],
                    output: { bands: 3 }
                };
            }
            function evaluatePixel(sample) {
                let ndvi = (sample.B08 - sample.B04) / (sample.B08 + sample.B04);
                if (ndvi < 0.2) return [0.5, 0.1, 0.1];
                if (ndvi < 0.4) return [0.8, 0.7, 0.1];
                if (ndvi < 0.6) return [0.4, 0.8, 0.2];
                return [0.1, 0.6, 0.2];
            }
        """,
        'NDMI': """
            //VERSION=3
            function setup() {
                return {
                    input: ["B08", "B11"],
                    output: { bands: 3 }
                };
            }
            function evaluatePixel(sample) {
                let ndmi = (sample.B08 - sample.B11) / (sample.B08 + sample.B11);
                if (ndmi < 0.2) return [0.5, 0.3, 0.2];
                if (ndmi < 0.4) return [0.1, 0.7, 0.8];
                return [0.1, 0.4, 0.8];
            }
        """,
        'SWIR': """
            //VERSION=3
            function setup() {
                return {
                    input: ["B12", "B11", "B04"],
                    output: { bands: 3 }
                };
            }
            function evaluatePixel(sample) {
                return [sample.B12 * 2.5, sample.B11 * 2.5, sample.B04 * 2.5];
            }
        """
    }
    
    request_body = {
        "input": {
            "bounds": {
                "bbox": bbox,
                "properties": {"crs": "http://www.opengis.net/def/crs/EPSG/0/4326"}
            },
            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {
                    "timeRange": {
                        "from": f"{date_from}T00:00:00Z",
                        "to": f"{date_to}T23:59:59Z"
                    },
                    "maxCloudCoverage": 50
                }
            }]
        },
        "output": {
            "width": 512,
            "height": 512,
            "responses": [{
                "identifier": "default",
                "format": {"type": "image/jpeg"}
            }]
        },
        "evalscript": evalscripts.get(layer_type, evalscripts['TRUE_COLOR'])
    }
    
    labels = {
        'TRUE_COLOR': 'True Color (RGB)',
        'NDVI': 'NDVI (Vegetatsiya)',
        'NDMI': 'NDMI (Namlik)',
        'SWIR': 'SWIR Composite'
    }
    
    descs = {
        'TRUE_COLOR': 'Dalaning tabiiy ranglarda ko\'rinishi',
        'NDVI': 'O\'simlik faolligi va biomassa',
        'NDMI': 'O\'simlik va tuproq namligi',
        'SWIR': 'Tuproq va stress tahlili'
    }
    
    return {
        'url': 'https://services.sentinel-hub.com/api/v1/process',
        'method': 'POST',
        'headers': {
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        },
        'body': json.dumps(request_body),
        'label': labels[layer_type],
        'desc': descs[layer_type],
        'type': layer_type.lower()
    }

def get_fallback_images(lat, lon):
    """Fallback to Mapbox if Sentinel Hub fails"""
    zoom = 14
    mapbox_token = "pk.eyJ1IjoibWFwYm94IiwiYSI6ImNpejY4NXVycTA2emYycXBndHRqcmZ3N3gifQ.rJcFIG214AriISLbB6B5aw"
    
    today = datetime.now().strftime('%Y-%m-%d')
    
    return {
        'success': True,
        'images': {
            'true_color': {
                'url': f"https://api.mapbox.com/styles/v1/mapbox/satellite-v9/static/{lon},{lat},{zoom},0/512x512@2x?access_token={mapbox_token}",
                'label': 'True Color (RGB)',
                'desc': 'Dalaning tabiiy ranglarda ko\'rinishi',
                'type': 'mapbox'
            },
            'ndvi': {'url': 'fallback', 'label': 'NDVI', 'desc': 'Canvas fallback', 'type': 'canvas'},
            'ndmi': {'url': 'fallback', 'label': 'NDMI', 'desc': 'Canvas fallback', 'type': 'canvas'},
            'swir': {'url': 'fallback', 'label': 'SWIR', 'desc': 'Canvas fallback', 'type': 'canvas'}
        },
        'actual_image_date': today,
        'note': 'Mapbox Satellite (hozirgi)'
    }

def analyze(data):
    lat = data['latitude']
    lon = data['longitude']
    date = data['date']
    area = data['area']
    
    # Simulate indices
    ndvi = 0.3 + random.random() * 0.5
    ndmi = 0.2 + random.random() * 0.4
    ndwi = 0.1 + random.random() * 0.3
    ndre = 0.4 + random.random() * 0.3
    swir1 = 0.2 + random.random() * 0.2
    swir2 = 0.1 + random.random() * 0.2
    
    # Irrigation
    water_stress = (1-ndmi)*0.6 + (1-ndwi)*0.3 + swir1*0.1
    if water_stress > 0.7:
        status = 'critical'
        water_mm = 25 + random.random() * 8
    elif water_stress > 0.45:
        status = 'warning'
        water_mm = 15 + random.random() * 8
    else:
        status = 'optimal'
        water_mm = 0
    
    irrigation = {
        'status': status,
        'icon': '🚨' if status=='critical' else ('⚠️' if status=='warning' else '✅'),
        'title': 'Kritik' if status=='critical' else ('Ogohlantirish' if status=='warning' else 'Optimal'),
        'advice': 'Darhol sug\'orish kerak' if status=='critical' else ('2-3 kun ichida sug\'orish' if status=='warning' else 'Hozircha kerak emas'),
        'action': 'Darhol harakat' if status=='critical' else ('Rejalashtiring' if status=='warning' else 'Monitoring davom eting'),
        'days_until': 'Darhol' if status=='critical' else ('2-3 kun' if status=='warning' else '5-7 kun'),
        'confidence': 0.91,
        'water_needed': {
            'mm': round(water_mm, 1),
            'liters': int(water_mm * area * 10000),
            'm3': round(water_mm * area * 10, 1)
        }
    }
    
    # Crop
    has_crop = ndvi >= 0.2
    if not has_crop:
        crop = {
            'name': 'Ekin aniqlanmadi',
            'icon': '🌱',
            'season': '-',
            'has_crop': False,
            'health_status': 'Dalada ekin yoq',
            'health_icon': '⚠️',
            'water_req': '-',
            'confidence': 0.95
        }
    elif ndvi < 0.35:
        crop = {
            'name': 'Ekin turi aniqlanmadi',
            'icon': '❓',
            'season': 'Noma\'lum',
            'has_crop': True,
            'health_status': 'Juda kichik',
            'health_icon': '⚠️',
            'water_req': 'Aniqlanmadi',
            'confidence': 0.45
        }
    else:
        crops = ['Paxta 🌸', 'Bugdoy 🌾', 'Meva 🍎', 'Sabzavot 🥬']
        idx = int((lat*lon*100) % len(crops))
        crop_name = crops[idx].split()[0]
        crop_icon = crops[idx].split()[1]
        crop = {
            'name': crop_name,
            'icon': crop_icon,
            'season': 'Bahor-Yoz',
            'has_crop': True,
            'health_status': 'Optimal' if ndvi>0.6 else 'Ortacha',
            'health_icon': '✅' if ndvi>0.6 else '⚠️',
            'water_req': 'Yuqori',
            'confidence': 0.88
        }
    
    # Disease
    stress_idx = abs(ndvi - ndre)
    if stress_idx > 0.18 and ndvi < 0.5:
        disease = {
            'status': 'detected',
            'icon': '🦠',
            'severity': 'Yuqori',
            'type': 'Kasallik aniqlandi',
            'advice': 'Darhol tekshiring'
        }
    elif stress_idx > 0.12:
        disease = {
            'status': 'stress',
            'icon': '⚠️',
            'severity': 'Ortacha',
            'type': 'Stress holati',
            'advice': 'Monitoring qiling'
        }
    else:
        disease = {
            'status': 'healthy',
            'icon': '✅',
            'severity': 'Yoq',
            'type': 'Soghlom',
            'advice': 'Hammasi yaxshi'
        }
    
    # Soil
    salinity_idx = (swir1 - swir2) / (swir1 + swir2 + 0.001)
    if abs(salinity_idx) > 0.35:
        salinity_level = 'Yuqori'
        salinity_icon = '🚨'
    elif abs(salinity_idx) > 0.20:
        salinity_level = 'Ortacha'
        salinity_icon = '⚠️'
    else:
        salinity_level = 'Normal'
        salinity_icon = '✅'
    
    soil = {
        'salinity': {
            'level': salinity_level,
            'icon': salinity_icon,
            'ec_estimate': f'EC {abs(salinity_idx)*20:.1f} dS/m',
            'recommendation': 'Drainage kerak' if abs(salinity_idx)>0.35 else 'Monitoring'
        },
        'moisture': {
            'level': 'Yuqori' if ndmi>0.4 else ('Ortacha' if ndmi>0.2 else 'Past'),
            'icon': '💧' if ndmi>0.4 else ('💦' if ndmi>0.2 else '🏜️'),
            'percentage': f'{int(ndmi*100)}%'
        },
        'ph_estimate': 7.2 + random.random(),
        'organic_matter': 2.5 + random.random() * 2,
        'soil_health_score': (1 - abs(salinity_idx)) * 0.5 + ndmi * 0.5
    }
    
    # Yield
    yield_idx = (ndvi*0.5 + ndmi*0.3 + ndre*0.2) * 10
    tons = max(0, yield_idx * 0.8)
    
    if yield_idx >= 7.5:
        category = {'level': 'Alo', 'icon': '🏆'}
    elif yield_idx >= 5.5:
        category = {'level': 'Yaxshi', 'icon': '⭐'}
    elif yield_idx >= 3.5:
        category = {'level': 'Ortacha', 'icon': '📊'}
    else:
        category = {'level': 'Past', 'icon': '📉'}
    
    result = {
        'success': True,
        'timestamp': datetime.now().isoformat(),
        'location': {
            'latitude': lat,
            'longitude': lon,
            'date': date,
            'season': 'Yoz',
            'area_ha': area
        },
        'indices': {
            'ndvi': round(ndvi, 3),
            'ndmi': round(ndmi, 3),
            'ndwi': round(ndwi, 3),
            'ndre': round(ndre, 3),
            'swir1': round(swir1, 3),
            'swir2': round(swir2, 3)
        },
        'irrigation': irrigation,
        'crop_type': crop,
        'disease_detection': disease,
        'soil_analysis': soil,
        'yield_prediction': {
            'yield_index': round(yield_idx, 2),
            'tons_per_hectare': round(tons, 2),
            'total_yield_tons': round(tons * area, 2),
            'category': category,
            'confidence': 0.78,
            'estimated_value': int(tons * area * 3500000)
        },
        'overall_health_score': round((ndvi + ndmi + (1-abs(salinity_idx))) / 3, 2)
    }
    
    return result

if __name__ == '__main__':
    print('='*70)
    print('🌾 AI-IRRIGATSIYA TIZIMI - BACKEND SERVER')
    print('='*70)
    print('📡 API: http://localhost:5000')
    print('🎯 Endpoint: POST /api/analyze')
    print('='*70)
    print('\n✅ Backend tayyor! Frontend ni ishga tushiring.\n')
    
    server = HTTPServer(('localhost', 5000), Handler)
    server.serve_forever()
