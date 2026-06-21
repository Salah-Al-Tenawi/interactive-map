# -*- coding: utf-8 -*-
"""تحويل طبقات GeoPackage إلى GeoJSON باستخدام sqlite3 فقط (بدون GDAL)."""
import sqlite3, struct, json, sys

def parse_wkb(buf, pos):
    byte_order = buf[pos]; pos += 1
    endian = '<' if byte_order == 1 else '>'
    gtype = struct.unpack_from(endian + 'I', buf, pos)[0]; pos += 4
    # دعم ISO WKB (Z/M) و EWKB
    has_z = (gtype & 0x80000000) or (1000 <= (gtype % 4000) < 2000)
    has_m = (gtype & 0x40000000) or (2000 <= (gtype % 4000) < 3000)
    base = gtype & 0xFF
    if gtype >= 1000:
        base = gtype % 1000
    ndim = 2 + (1 if has_z else 0) + (1 if has_m else 0)

    def read_point():
        nonlocal pos
        vals = struct.unpack_from(endian + 'd'*ndim, buf, pos); pos += 8*ndim
        return [vals[0], vals[1]]

    def read_ring():
        nonlocal pos
        n = struct.unpack_from(endian + 'I', buf, pos)[0]; pos += 4
        return [read_point() for _ in range(n)]

    def read_polygon():
        nonlocal pos
        nr = struct.unpack_from(endian + 'I', buf, pos)[0]; pos += 4
        return [read_ring() for _ in range(nr)]

    if base == 1:
        return {'type': 'Point', 'coordinates': read_point()}, pos
    if base == 2:
        return {'type': 'LineString', 'coordinates': read_ring()}, pos
    if base == 3:
        return {'type': 'Polygon', 'coordinates': read_polygon()}, pos
    if base in (4, 5, 6, 7):
        n = struct.unpack_from(endian + 'I', buf, pos)[0]; pos += 4
        geoms = []
        for _ in range(n):
            g, pos = parse_wkb(buf, pos)
            geoms.append(g)
        if base == 4:
            return {'type': 'MultiPoint', 'coordinates': [g['coordinates'] for g in geoms]}, pos
        if base == 5:
            return {'type': 'MultiLineString', 'coordinates': [g['coordinates'] for g in geoms]}, pos
        if base == 6:
            return {'type': 'MultiPolygon', 'coordinates': [g['coordinates'] for g in geoms]}, pos
        return {'type': 'GeometryCollection', 'geometries': geoms}, pos
    raise ValueError('unsupported wkb type %d' % base)

def gpkg_geom_to_geojson(blob):
    # رأس GeoPackage الثنائي
    flags = blob[3]
    env_ind = (flags >> 1) & 0x07
    env_sizes = {0:0,1:32,2:48,3:48,4:64}
    pos = 8 + env_sizes[env_ind]   # 2 magic +1 ver +1 flags +4 srs_id + envelope
    geom, _ = parse_wkb(blob, pos)
    return geom

def convert(path, out):
    c = sqlite3.connect(path)
    tn, gcol = c.execute('select table_name, column_name from gpkg_geometry_columns').fetchone()
    cols = [r[1] for r in c.execute('PRAGMA table_info("%s")' % tn)]
    prop_cols = [x for x in cols if x not in (gcol, 'fid')]
    feats = []
    sel = '"%s",' % gcol + ','.join('"%s"' % x for x in prop_cols)
    for row in c.execute('select %s from "%s"' % (sel, tn)):
        geom = gpkg_geom_to_geojson(row[0])
        props = {prop_cols[i]: row[i+1] for i in range(len(prop_cols))}
        feats.append({'type': 'Feature', 'geometry': geom, 'properties': props})
    fc = {'type': 'FeatureCollection', 'name': tn, 'features': feats}
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(fc, f, ensure_ascii=False)
    print('wrote', out, 'features:', len(feats))

if __name__ == '__main__':
    convert(sys.argv[1], sys.argv[2])
