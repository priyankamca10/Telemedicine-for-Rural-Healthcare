"""Admin pharmacy and stock management for the existing Nabha Flask application."""
import csv
import io
import math
import secrets
from hmac import compare_digest
from flask import request, redirect, url_for, flash, session, abort, Response


def install(app, db, Medicine, role_required):
    class Pharmacy(db.Model):
        __tablename__ = 'pharmacy'
        id = db.Column(db.Integer, primary_key=True)
        name = db.Column(db.String(120), nullable=False, unique=True)
        address = db.Column(db.String(220), nullable=False, default='')
        village = db.Column(db.String(100), nullable=False, default='')
        phone = db.Column(db.String(30), nullable=False, default='')
        lat = db.Column(db.Float, nullable=False, default=20.990)
        lng = db.Column(db.Float, nullable=False, default=74.314)

    def csrf():
        session.setdefault('pharmacy_csrf', secrets.token_urlsafe(32))
        if not compare_digest(session['pharmacy_csrf'], request.form.get('csrf_token', '')):
            abort(400, 'Invalid form token')

    def back():
        return redirect(url_for('admin_dashboard') + '#pharmacies')

    def fields():
        name = request.form.get('name', '').strip()
        address = request.form.get('address', '').strip()
        village = request.form.get('village', '').strip()
        phone = request.form.get('phone', '').strip()
        try:
            lat = float(request.form.get('lat', ''))
            lng = float(request.form.get('lng', ''))
        except (ValueError, TypeError):
            raise ValueError('Enter valid latitude and longitude.')
        if not 2 <= len(name) <= 120 or not 2 <= len(address) <= 220 or not 2 <= len(village) <= 100:
            raise ValueError('Name, address, and village are required.')
        if len(phone) > 30 or not math.isfinite(lat) or not math.isfinite(lng) or not -90 <= lat <= 90 or not -180 <= lng <= 180:
            raise ValueError('Invalid phone or map coordinates.')
        return dict(name=name, address=address, village=village, phone=phone, lat=lat, lng=lng)

    def sync_inventory(shop, old_name=None):
        q = Medicine.query.filter_by(pharmacy=old_name if old_name is not None else shop.name)
        for m in q.all():
            m.pharmacy, m.address, m.village, m.phone, m.lat, m.lng = (shop.name, shop.address, shop.village, shop.phone, shop.lat, shop.lng)

    def bootstrap():
        """Non-destructively register existing inventory shops as editable pharmacies."""
        for m in Medicine.query.order_by(Medicine.id).all():
            if m.pharmacy and not Pharmacy.query.filter_by(name=m.pharmacy).first():
                db.session.add(Pharmacy(name=m.pharmacy, address=m.address or '', village=m.village or '', phone=m.phone or '', lat=m.lat if m.lat is not None else 20.990, lng=m.lng if m.lng is not None else 74.314))
        db.session.commit()

    @app.route('/admin/pharmacy/create', methods=['POST'])
    @role_required('admin')
    def pharmacy_create():
        csrf()
        try:
            data = fields()
            if Pharmacy.query.filter(db.func.lower(Pharmacy.name) == data['name'].lower()).first():
                raise ValueError('That pharmacy already exists.')
            db.session.add(Pharmacy(**data)); db.session.commit()
            flash('Pharmacy added. Add medicines below to show it on the patient page.')
        except ValueError as exc:
            db.session.rollback(); flash(str(exc))
        return back()

    @app.route('/admin/pharmacy/<int:pid>/edit', methods=['POST'])
    @role_required('admin')
    def pharmacy_edit(pid):
        csrf(); shop = db.get_or_404(Pharmacy, pid)
        try:
            data = fields()
            other = Pharmacy.query.filter(db.func.lower(Pharmacy.name) == data['name'].lower(), Pharmacy.id != pid).first()
            if other: raise ValueError('Another pharmacy already has this name.')
            old = shop.name
            for key, value in data.items(): setattr(shop, key, value)
            sync_inventory(shop, old)
            db.session.commit(); flash('Pharmacy details and medicine locations updated.')
        except ValueError as exc:
            db.session.rollback(); flash(str(exc))
        return back()

    @app.route('/admin/pharmacy/<int:pid>/delete', methods=['POST'])
    @role_required('admin')
    def pharmacy_delete(pid):
        csrf(); shop = db.get_or_404(Pharmacy, pid)
        if request.form.get('confirm_name', '').strip() != shop.name:
            flash('Deletion cancelled: enter the exact pharmacy name.'); return back()
        Medicine.query.filter_by(pharmacy=shop.name).delete(synchronize_session=False)
        db.session.delete(shop); db.session.commit(); flash('Pharmacy and its inventory deleted.')
        return back()

    @app.route('/admin/pharmacy/<int:pid>/stock', methods=['POST'])
    @role_required('admin')
    def pharmacy_stock_save(pid):
        csrf(); shop = db.get_or_404(Pharmacy, pid)
        name = request.form.get('medicine', '').strip()
        try:
            quantity = int(request.form.get('stock', ''))
            if not 1 <= len(name) <= 100 or not 0 <= quantity <= 1000000: raise ValueError()
        except ValueError:
            flash('Enter a medicine name and a valid nonnegative stock quantity.'); return back()
        m = Medicine.query.filter(Medicine.pharmacy == shop.name, db.func.lower(Medicine.name) == name.lower()).first()
        if m: m.stock = quantity
        else: db.session.add(Medicine(name=name, stock=quantity, pharmacy=shop.name, address=shop.address, village=shop.village, phone=shop.phone, lat=shop.lat, lng=shop.lng))
        db.session.commit(); flash('Medicine stock saved.'); return back()

    @app.route('/admin/pharmacy/stock/<int:mid>/delete', methods=['POST'])
    @role_required('admin')
    def pharmacy_stock_delete(mid):
        csrf(); m = db.get_or_404(Medicine, mid)
        if request.form.get('confirm') != 'yes': abort(400)
        db.session.delete(m); db.session.commit(); flash('Medicine removed from this pharmacy.'); return back()

    @app.route('/admin/pharmacy/<int:pid>/csv', methods=['POST'])
    @role_required('admin')
    def pharmacy_csv(pid):
        csrf(); shop = db.get_or_404(Pharmacy, pid)
        upload = request.files.get('csv_file')
        if not upload or not upload.filename.lower().endswith('.csv'):
            flash('Select a CSV file.'); return back()
        raw = upload.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            flash('CSV exceeds 1 MB.'); return back()
        try:
            reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''))
            if not reader.fieldnames or not {'medicine', 'stock'}.issubset(set(reader.fieldnames)):
                raise ValueError('CSV must have medicine,stock columns.')
            prepared = {}
            for i, row in enumerate(reader, start=2):
                name = (row.get('medicine') or '').strip()
                qty = int((row.get('stock') or '').strip())
                if not 1 <= len(name) <= 100 or not 0 <= qty <= 1000000:
                    raise ValueError(f'Invalid medicine or stock on row {i}.')
                if name.lower() in prepared: raise ValueError(f'Duplicate medicine on row {i}.')
                prepared[name.lower()] = (name, qty)
            if not prepared: raise ValueError('CSV is empty.')
            for lower, (name, qty) in prepared.items():
                m = Medicine.query.filter(Medicine.pharmacy == shop.name, db.func.lower(Medicine.name) == lower).first()
                if m: m.stock = qty
                else: db.session.add(Medicine(name=name, stock=qty, pharmacy=shop.name, address=shop.address, village=shop.village, phone=shop.phone, lat=shop.lat, lng=shop.lng))
            db.session.commit(); flash(f'Imported or updated {len(prepared)} medicines. Other inventory was preserved.')
        except (UnicodeError, csv.Error, ValueError) as exc:
            db.session.rollback(); flash(f'CSV not imported: {exc}')
        return back()

    @app.route('/admin/pharmacy/csv-template')
    @role_required('admin')
    def pharmacy_csv_template():
        return Response('medicine,stock\nParacetamol 500mg,25\nORS Sachet,12\n', mimetype='text/csv', headers={'Content-Disposition': 'attachment; filename=pharmacy_stock_template.csv'})

    return Pharmacy, bootstrap
