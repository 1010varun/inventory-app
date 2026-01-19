import sys
import os
import re
from datetime import datetime
from pymongo import MongoClient
from bson.objectid import ObjectId
# from xhtml2pdf import pisa
# from io import BytesIO
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QTableWidget, QTableWidgetItem, QStackedWidget, QComboBox,
    QHeaderView, QSpinBox, QLineEdit, QDialog, QMessageBox, QCompleter,
    QTextEdit, QFileDialog
)
from PyQt6.QtCore import Qt, QStringListModel
from jinja2 import Environment, FileSystemLoader
from weasyprint import HTML


# ----------------------- Database Setup -----------------------
class Database:
    def __init__(self):
        # Connect to MongoDB (default localhost:27017)
        self.client = MongoClient('mongodb://localhost:27017/')
        self.db = self.client['billing_db']
        
        # Collections
        self.items = self.db['items']
        self.customers = self.db['customers']
        self.bills = self.db['bills']
        
        # Create indexes for better performance
        self.items.create_index('name', unique=True)
        
    def close(self):
        self.client.close()


# ----------------------- Reusable UI Elements -----------------------
def styled_button(text):
    btn = QPushButton(text)
    btn.setStyleSheet("""
        QPushButton {
            background-color: #0078D7;
            color: white;
            border-radius: 6px;
            font-weight: 600;
            padding: 8px 16px;
        }
        QPushButton:hover { background-color: #005fa3; }
    """)
    return btn


def header_label(text):
    label = QLabel(text)
    label.setStyleSheet("font-size: 22px; font-weight: bold; margin-bottom: 10px;")
    return label


# ----------------------- Dialogs -----------------------
class AddItemDialog(QDialog):
    def __init__(self, parent=None, existing=None):
        super().__init__(parent)
        self.setWindowTitle("Add / Edit Item")
        self.setFixedSize(300, 300)
        layout = QVBoxLayout(self)

        self.name_input = QLineEdit()
        self.mrp_input = QLineEdit()
        self.price_input = QLineEdit()
        self.stock_input = QSpinBox()
        self.stock_input.setMinimum(0)
        self.stock_input.setMaximum(999999)
        self.stock_input.setValue(0)

        layout.addWidget(QLabel("Item Name:"))
        layout.addWidget(self.name_input)
        layout.addWidget(QLabel("MRP:"))
        layout.addWidget(self.mrp_input)
        layout.addWidget(QLabel("Selling Price:"))
        layout.addWidget(self.price_input)
        layout.addWidget(QLabel("Stock (pieces):"))
        layout.addWidget(self.stock_input)

        save_btn = styled_button("💾 Save Item")
        save_btn.clicked.connect(self.save)
        layout.addWidget(save_btn)

        if existing:
            self.name_input.setText(existing['name'])
            self.mrp_input.setText(str(existing['mrp']))
            self.price_input.setText(str(existing['selling_price']))
            self.stock_input.setValue(existing.get('stock', 0))

    def save(self):
        if not self.name_input.text() or not self.mrp_input.text() or not self.price_input.text():
            QMessageBox.warning(self, "Error", "Please fill all fields.")
            return
        try:
            float(self.mrp_input.text())
            float(self.price_input.text())
        except ValueError:
            QMessageBox.warning(self, "Error", "MRP and Selling Price must be numbers.")
            return
        self.accept()

    def get_data(self):
        return {
            'name': self.name_input.text(),
            'mrp': float(self.mrp_input.text()),
            'selling_price': float(self.price_input.text()),
            'stock': self.stock_input.value()
        }


class AddCustomerDialog(QDialog):
    def __init__(self, parent=None, existing=None):
        super().__init__(parent)
        self.setWindowTitle("Add / Edit Customer")
        self.setFixedSize(300, 250)
        layout = QVBoxLayout(self)

        self.name_input = QLineEdit()
        self.phone_input = QLineEdit()
        self.email_input = QLineEdit()

        layout.addWidget(QLabel("Name:"))
        layout.addWidget(self.name_input)
        layout.addWidget(QLabel("Phone:"))
        layout.addWidget(self.phone_input)
        layout.addWidget(QLabel("Email:"))
        layout.addWidget(self.email_input)

        save_btn = styled_button("💾 Save Customer")
        save_btn.clicked.connect(self.save)
        layout.addWidget(save_btn)

        if existing:
            self.name_input.setText(existing['name'])
            self.phone_input.setText(existing['phone'])
            self.email_input.setText(existing.get('email', ''))

    def save(self):
        if not self.name_input.text() or not self.phone_input.text():
            QMessageBox.warning(self, "Error", "Please fill required fields (Name and Phone).")
            return
        self.accept()

    def get_data(self):
        return {
            'name': self.name_input.text(),
            'phone': self.phone_input.text(),
            'email': self.email_input.text()
        }


class AddBillItemDialog(QDialog):
    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Item to Bill")
        self.setFixedSize(350, 280)

        layout = QVBoxLayout(self)
        self.items = items
        self.selected_item = None

        layout.addWidget(QLabel("Search Item:"))
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Type to search...")
        layout.addWidget(self.search_input)

        completer = QCompleter()
        model = QStringListModel([item['name'] for item in items])
        completer.setModel(model)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search_input.setCompleter(completer)

        # Stock display label
        self.stock_label = QLabel("Available Stock: -")
        self.stock_label.setStyleSheet("color: #666; font-style: italic;")
        layout.addWidget(self.stock_label)

        layout.addWidget(QLabel("Selling Price:"))
        self.price_input = QLineEdit()
        layout.addWidget(self.price_input)

        layout.addWidget(QLabel("MRP:"))
        self.mrp_input = QLineEdit()
        layout.addWidget(self.mrp_input)

        layout.addWidget(QLabel("Quantity:"))
        self.qty_input = QSpinBox()
        self.qty_input.setMinimum(1)
        self.qty_input.setMaximum(9999)
        self.qty_input.setValue(1)
        layout.addWidget(self.qty_input)

        # Styled Add to Bill button
        add_btn = QPushButton("➕ Add to Bill")
        add_btn.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                border-radius: 6px;
                font-weight: 600;
                padding: 10px 20px;
                font-size: 14px;
            }
            QPushButton:hover { background-color: #218838; }
        """)
        add_btn.clicked.connect(self.validate_and_accept)
        layout.addWidget(add_btn)

        self.search_input.textChanged.connect(self.update_price_and_stock)

    def update_price_and_stock(self):
        name = self.search_input.text().strip().lower()
        self.selected_item = None
        for item in self.items:
            if item['name'].lower() == name:
                self.selected_item = item
                self.price_input.setText(str(item['selling_price']))
                self.mrp_input.setText(str(item['mrp']))
                stock = item.get('stock', 0)
                if stock > 0:
                    self.stock_label.setText(f"Available Stock: {stock} pieces")
                    self.stock_label.setStyleSheet("color: #28a745; font-weight: bold;")
                else:
                    self.stock_label.setText("⚠️ Out of Stock!")
                    self.stock_label.setStyleSheet("color: #dc3545; font-weight: bold;")
                break
        else:
            self.stock_label.setText("Available Stock: -")
            self.stock_label.setStyleSheet("color: #666; font-style: italic;")

    def validate_and_accept(self):
        if not self.search_input.text() or not self.price_input.text():
            QMessageBox.warning(self, "Error", "Please select an item and enter price.")
            return
        try:
            float(self.price_input.text())
        except ValueError:
            QMessageBox.warning(self, "Error", "Price must be a number.")
            return
        
        # Check stock availability
        if self.selected_item:
            available_stock = self.selected_item.get('stock', 0)
            requested_qty = self.qty_input.value()
            if requested_qty > available_stock:
                QMessageBox.warning(
                    self, 
                    "Insufficient Stock", 
                    f"Only {available_stock} pieces available in stock.\n"
                    f"Please reduce the quantity."
                )
                return
        
        self.accept()

    def get_item(self):
        return {
            'name': self.search_input.text(),
            'quantity': self.qty_input.value(),
            'price': float(self.price_input.text()),
            'mrp': float(self.mrp_input.text())
        }


# ----------------------- Main App -----------------------
class BillingApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Billing Software - MongoDB Edition")
        self.setGeometry(100, 100, 950, 650)
        self.db = Database()
        self.init_ui()

    def init_ui(self):
        cw = QWidget()
        self.setCentralWidget(cw)
        layout = QVBoxLayout(cw)

        # Navigation bar
        nav = QHBoxLayout()
        self.dashboard_btn = styled_button("🏠 Dashboard")
        self.items_btn = styled_button("📦 Items")
        self.customers_btn = styled_button("👥 Customers")
        self.bill_btn = styled_button("🧾 Create Bill")
        self.bills_history_btn = styled_button("📋 Bills History")
        
        for b in [self.dashboard_btn, self.items_btn, self.customers_btn, self.bill_btn, self.bills_history_btn]:
            nav.addWidget(b)
        layout.addLayout(nav)

        # Stacked widget for pages
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        # Create pages
        self.dashboard = self.page_dashboard()
        self.items = self.page_items()
        self.customers = self.page_customers()
        self.billing = self.page_billing()
        self.bills_history = self.page_bills_history()

        for p in [self.dashboard, self.items, self.customers, self.billing, self.bills_history]:
            self.stack.addWidget(p)

        # Connect navigation buttons
        self.dashboard_btn.clicked.connect(lambda: self.switch_to_dashboard())
        self.items_btn.clicked.connect(lambda: self.stack.setCurrentWidget(self.items))
        self.customers_btn.clicked.connect(lambda: self.stack.setCurrentWidget(self.customers))
        self.bill_btn.clicked.connect(lambda: self.switch_to_billing())
        self.bills_history_btn.clicked.connect(lambda: self.switch_to_bills_history())
        
        self.refresh_dashboard()

    def switch_to_dashboard(self):
        self.stack.setCurrentWidget(self.dashboard)
        self.refresh_dashboard()

    def switch_to_billing(self):
        self.stack.setCurrentWidget(self.billing)
        self.load_customer_dropdown()
        self.bill_table.setRowCount(0)

    # ---------------- Dashboard Page ----------------
    def page_dashboard(self):
        page = QWidget()
        self.dash_label = QLabel()
        self.dash_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dash_label.setStyleSheet("font-size: 18px; padding: 20px;")
        layout = QVBoxLayout(page)
        layout.addWidget(header_label("📊 Dashboard"))
        layout.addWidget(self.dash_label)
        layout.addStretch()
        return page

    def refresh_dashboard(self):
        items_count = self.db.items.count_documents({})
        customers_count = self.db.customers.count_documents({})
        bills_count = self.db.bills.count_documents({})
        
        total_revenue = 0
        for bill in self.db.bills.find():
            total_revenue += bill.get('total', 0)
        
        self.dash_label.setText(
            f"📦 Items: {items_count}\n"
            f"👥 Customers: {customers_count}\n"
            f"🧾 Bills: {bills_count}\n"
            f"💰 Total Revenue: ₹{total_revenue:.2f}"
        )

    # ---------------- Items Page ----------------
    def page_items(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(header_label("📦 Items"))

        self.items_table = QTableWidget(0, 4)
        self.items_table.setHorizontalHeaderLabels(["Name", "MRP", "Selling Price", "Stock"])
        self.items_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.items_table)

        btns = QHBoxLayout()
        add = styled_button("➕ Add")
        edit = styled_button("✏️ Edit")
        delete = styled_button("🗑️ Delete")
        add_stock = styled_button("📦 Add Stock")
        refresh = styled_button("🔄 Refresh")
        
        add.clicked.connect(self.add_item)
        edit.clicked.connect(self.edit_item)
        delete.clicked.connect(self.delete_item)
        add_stock.clicked.connect(self.add_stock_to_item)
        refresh.clicked.connect(self.load_items)
        
        btns.addWidget(add)
        btns.addWidget(edit)
        btns.addWidget(delete)
        btns.addWidget(add_stock)
        btns.addWidget(refresh)
        layout.addLayout(btns)
        
        self.load_items()
        return page

    def load_items(self):
        self.items_table.setRowCount(0)
        items = list(self.db.items.find())
        
        for item in items:
            row = self.items_table.rowCount()
            self.items_table.insertRow(row)
            
            # Store the MongoDB _id in the first column (hidden data)
            name_item = QTableWidgetItem(item['name'])
            name_item.setData(Qt.ItemDataRole.UserRole, str(item['_id']))
            self.items_table.setItem(row, 0, name_item)
            self.items_table.setItem(row, 1, QTableWidgetItem(str(item['mrp'])))
            self.items_table.setItem(row, 2, QTableWidgetItem(str(item['selling_price'])))
            
            # Stock column with color coding
            stock = item.get('stock', 0)
            stock_item = QTableWidgetItem(str(stock))
            if stock == 0:
                stock_item.setForeground(Qt.GlobalColor.red)
            elif stock < 10:
                stock_item.setForeground(Qt.GlobalColor.darkYellow)
            else:
                stock_item.setForeground(Qt.GlobalColor.darkGreen)
            self.items_table.setItem(row, 3, stock_item)

    def add_item(self):
        dialog = AddItemDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            try:
                self.db.items.insert_one(data)
                self.load_items()
                self.refresh_dashboard()
                QMessageBox.information(self, "Success", "Item added successfully!")
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Item already exists or error: {str(e)}")

    def edit_item(self):
        row = self.items_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select an item first.")
            return
        
        item_id = self.items_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        item = self.db.items.find_one({'_id': ObjectId(item_id)})
        
        dialog = AddItemDialog(self, item)
        if dialog.exec():
            data = dialog.get_data()
            try:
                self.db.items.update_one({'_id': ObjectId(item_id)}, {'$set': data})
                self.load_items()
                QMessageBox.information(self, "Success", "Item updated successfully!")
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Error updating item: {str(e)}")

    def delete_item(self):
        row = self.items_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select an item first.")
            return
        
        reply = QMessageBox.question(
            self, 'Confirm Delete',
            'Are you sure you want to delete this item?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            item_id = self.items_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.db.items.delete_one({'_id': ObjectId(item_id)})
            self.load_items()
            self.refresh_dashboard()
            QMessageBox.information(self, "Success", "Item deleted successfully!")

    def add_stock_to_item(self):
        row = self.items_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select an item first.")
            return
        
        item_id = self.items_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        item = self.db.items.find_one({'_id': ObjectId(item_id)})
        current_stock = item.get('stock', 0)
        
        # Create dialog for adding stock
        dialog = QDialog(self)
        dialog.setWindowTitle("Add Stock")
        dialog.setFixedSize(300, 150)
        layout = QVBoxLayout(dialog)
        
        layout.addWidget(QLabel(f"Item: {item['name']}"))
        layout.addWidget(QLabel(f"Current Stock: {current_stock}"))
        
        layout.addWidget(QLabel("Add Pieces:"))
        qty_input = QSpinBox()
        qty_input.setMinimum(1)
        qty_input.setMaximum(999999)
        qty_input.setValue(1)
        layout.addWidget(qty_input)
        
        add_btn = styled_button("➕ Add Stock")
        add_btn.clicked.connect(dialog.accept)
        layout.addWidget(add_btn)
        
        if dialog.exec():
            qty_to_add = qty_input.value()
            self.db.items.update_one(
                {'_id': ObjectId(item_id)},
                {'$inc': {'stock': qty_to_add}}
            )
            self.load_items()
            QMessageBox.information(
                self, 
                "Stock Added", 
                f"Added {qty_to_add} pieces to {item['name']}.\nNew stock: {current_stock + qty_to_add}"
            )

    # ---------------- Customers Page ----------------
    def page_customers(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(header_label("👥 Customers"))

        self.customers_table = QTableWidget(0, 3)
        self.customers_table.setHorizontalHeaderLabels(["Name", "Phone", "Email"])
        self.customers_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.customers_table)

        btns = QHBoxLayout()
        add = styled_button("➕ Add")
        edit = styled_button("✏️ Edit")
        delete = styled_button("🗑️ Delete")
        refresh = styled_button("🔄 Refresh")
        
        add.clicked.connect(self.add_customer)
        edit.clicked.connect(self.edit_customer)
        delete.clicked.connect(self.delete_customer)
        refresh.clicked.connect(self.load_customers)
        
        btns.addWidget(add)
        btns.addWidget(edit)
        btns.addWidget(delete)
        btns.addWidget(refresh)
        layout.addLayout(btns)
        
        self.load_customers()
        return page

    def load_customers(self):
        self.customers_table.setRowCount(0)
        customers = list(self.db.customers.find())
        
        for customer in customers:
            row = self.customers_table.rowCount()
            self.customers_table.insertRow(row)
            
            name_item = QTableWidgetItem(customer['name'])
            name_item.setData(Qt.ItemDataRole.UserRole, str(customer['_id']))
            self.customers_table.setItem(row, 0, name_item)
            self.customers_table.setItem(row, 1, QTableWidgetItem(customer['phone']))
            self.customers_table.setItem(row, 2, QTableWidgetItem(customer.get('email', '')))

    def add_customer(self):
        dialog = AddCustomerDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            self.db.customers.insert_one(data)
            self.load_customers()
            self.refresh_dashboard()
            QMessageBox.information(self, "Success", "Customer added successfully!")

    def edit_customer(self):
        row = self.customers_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select a customer first.")
            return
        
        cust_id = self.customers_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        customer = self.db.customers.find_one({'_id': ObjectId(cust_id)})
        
        dialog = AddCustomerDialog(self, customer)
        if dialog.exec():
            data = dialog.get_data()
            self.db.customers.update_one({'_id': ObjectId(cust_id)}, {'$set': data})
            self.load_customers()
            QMessageBox.information(self, "Success", "Customer updated successfully!")

    def delete_customer(self):
        row = self.customers_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select a customer first.")
            return
        
        reply = QMessageBox.question(
            self, 'Confirm Delete',
            'Are you sure you want to delete this customer?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            cust_id = self.customers_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.db.customers.delete_one({'_id': ObjectId(cust_id)})
            self.load_customers()
            self.refresh_dashboard()
            QMessageBox.information(self, "Success", "Customer deleted successfully!")

    # ---------------- Billing Page ----------------
    def page_billing(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(header_label("🧾 Create Bill"))

        # Customer selection
        cust_layout = QHBoxLayout()
        cust_layout.addWidget(QLabel("Select Customer:"))
        self.cust_select = QComboBox()
        cust_layout.addWidget(self.cust_select)
        add_cust = styled_button("➕ New Customer")
        add_cust.clicked.connect(self.add_customer_from_bill)
        cust_layout.addWidget(add_cust)
        layout.addLayout(cust_layout)

        self.bill_table = QTableWidget(0, 5)
        self.bill_table.setHorizontalHeaderLabels(["Item", "Qty", "MRP", "Rate", "Amount"])
        self.bill_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.bill_table)

        btns = QHBoxLayout()
        add_item = styled_button("➕ Add Item")
        remove_item = styled_button("➖ Remove Item")
        add_item.clicked.connect(self.add_bill_item)
        remove_item.clicked.connect(self.remove_bill_item)
        btns.addWidget(add_item)
        btns.addWidget(remove_item)
        layout.addLayout(btns)

        self.total_label = QLabel("Total: ₹0.00")
        self.total_label.setStyleSheet("font-size: 18px; font-weight: bold; padding: 10px;")
        layout.addWidget(self.total_label)

        gen_btn = styled_button("💾 Generate Bill")
        gen_btn.clicked.connect(self.generate_bill)
        layout.addWidget(gen_btn)
        
        return page

    def add_customer_from_bill(self):
        dialog = AddCustomerDialog(self)
        if dialog.exec():
            data = dialog.get_data()
            self.db.customers.insert_one(data)
            self.load_customer_dropdown()
            QMessageBox.information(self, "Success", "Customer added successfully!")

    def load_customer_dropdown(self):
        self.cust_select.clear()
        customers = list(self.db.customers.find())
        for customer in customers:
            self.cust_select.addItem(customer['name'], str(customer['_id']))

    def add_bill_item(self):
        items = list(self.db.items.find())
        if not items:
            QMessageBox.warning(self, "Error", "No items available. Please add items first.")
            return

        dialog = AddBillItemDialog(items, self)
        if dialog.exec():
            item_data = dialog.get_item()
            row = self.bill_table.rowCount()
            self.bill_table.insertRow(row)

            # Item name
            self.bill_table.setItem(row, 0, QTableWidgetItem(item_data['name']))

            # Quantity widget (col 1)
            qspin = QSpinBox()
            qspin.setMinimum(1)
            qspin.setMaximum(9999)
            qspin.setValue(item_data['quantity'])
            qspin.valueChanged.connect(self.update_bill_total)
            self.bill_table.setCellWidget(row, 1, qspin)

            # MRP (plain numeric, col 2)
            mrp_item = QTableWidgetItem(str(item_data.get('mrp', '')))
            mrp_item.setFlags(mrp_item.flags() | Qt.ItemFlag.ItemIsEnabled)  # read-only
            self.bill_table.setItem(row, 2, mrp_item)

            # Rate (plain numeric, col 3) - editable
            price_item = QTableWidgetItem(str(item_data.get('price', '')))
            price_item.setFlags(price_item.flags() | Qt.ItemFlag.ItemIsEditable)
            self.bill_table.setItem(row, 3, price_item)

            # Amount (formatted) - col 4
            qty = item_data['quantity']
            try:
                price_val = float(item_data.get('price', 0))
            except Exception:
                price_val = 0.0
            total = qty * price_val
            self.bill_table.setItem(row, 4, QTableWidgetItem(f"₹{total:.2f}"))

            self.update_bill_total()


    def remove_bill_item(self):
        row = self.bill_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select an item to remove.")
            return
        self.bill_table.removeRow(row)
        self.update_bill_total()

    def update_bill_total(self):
        total = 0.0
        for i in range(self.bill_table.rowCount()):
            qty_widget = self.bill_table.cellWidget(i, 1)
            if qty_widget:
                qty = qty_widget.value()
                # Rate is in column 3 (plain number)
                rate_item = self.bill_table.item(i, 3)
                if rate_item:
                    rate_text = rate_item.text().replace("₹", "").strip()
                    try:
                        rate = float(rate_text) if rate_text != "" else 0.0
                    except ValueError:
                        rate = 0.0

                    item_total = qty * rate
                    total += item_total

                    # Write formatted amount into column 4
                    self.bill_table.setItem(i, 4, QTableWidgetItem(f"₹{item_total:.2f}"))

        self.total_label.setText(f"Total: ₹{total:.2f}")


    def generate_bill(self):
        if self.cust_select.currentIndex() < 0:
            QMessageBox.warning(self, "Error", "Please select a customer.")
            return

        if self.bill_table.rowCount() == 0:
            QMessageBox.warning(self, "Error", "Please add at least one item to the bill.")
            return

        cust_id = self.cust_select.currentData()
        customer = self.db.customers.find_one({'_id': ObjectId(cust_id)})

        # Verify stock
        stock_issues = []
        for i in range(self.bill_table.rowCount()):
            name_item = self.bill_table.item(i, 0)
            if not name_item:
                continue
            name = name_item.text()
            qty = self.bill_table.cellWidget(i, 1).value()
            item_doc = self.db.items.find_one({'name': name})
            if item_doc:
                available_stock = item_doc.get('stock', 0)
                if qty > available_stock:
                    stock_issues.append(f"• {name}: Need {qty}, Available {available_stock}")

        if stock_issues:
            QMessageBox.warning(
                self,
                "Insufficient Stock",
                "Cannot generate bill. Stock issues:\n\n" + "\n".join(stock_issues)
            )
            return

        bill_items = []
        total = 0.0

        for i in range(self.bill_table.rowCount()):
            name_item = self.bill_table.item(i, 0)
            if not name_item:
                continue
            name = name_item.text()
            qty = self.bill_table.cellWidget(i, 1).value()

            # MRP is column 2
            mrp_text = self.bill_table.item(i, 2).text() if self.bill_table.item(i, 2) else ""
            try:
                mrp = float(mrp_text.replace("₹", "").strip()) if mrp_text != "" else 0.0
            except ValueError:
                mrp = 0.0

            # Rate is column 3 (plain number)
            rate_text = self.bill_table.item(i, 3).text() if self.bill_table.item(i, 3) else ""
            try:
                rate = float(rate_text.replace("₹", "").strip()) if rate_text != "" else 0.0
            except ValueError:
                rate = 0.0

            item_total = qty * rate
            total += item_total

            bill_items.append({
                'item_name': name,
                'quantity': qty,
                'mrp': mrp,
                'price': rate,
                'total': item_total
            })

            # Subtract stock
            self.db.items.update_one({'name': name}, {'$inc': {'stock': -qty}})

        bill_data = {
            'customer_id': ObjectId(cust_id),
            'customer_name': customer['name'],
            'customer_phone': customer['phone'],
            'items': bill_items,
            'total': total,
            'date': datetime.now()
        }

        result = self.db.bills.insert_one(bill_data)

        QMessageBox.information(
            self,
            "Bill Generated",
            f"Bill saved successfully!\n"
            f"Bill ID: {str(result.inserted_id)[:8]}...\n"
            f"Customer: {customer['name']}\n"
            f"Total: ₹{total:.2f}\n\n"
            f"Stock has been updated."
        )

        self.bill_table.setRowCount(0)
        self.total_label.setText("Total: ₹0.00")
        self.load_items()
        self.refresh_dashboard()


    # ---------------- Bills History Page ----------------
    def page_bills_history(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(header_label("📋 Bills History"))

        self.bills_history_table = QTableWidget(0, 5)
        self.bills_history_table.setHorizontalHeaderLabels(["Bill ID", "Customer", "Phone", "Total", "Date"])
        self.bills_history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.bills_history_table)

        btns = QHBoxLayout()
        refresh = styled_button("🔄 Refresh")
        view = styled_button("👁️ View Details")
        pdf = styled_button("📄 Generate PDF")
        delete = styled_button("🗑️ Delete Bill")
        
        refresh.clicked.connect(self.load_bills_history)
        view.clicked.connect(self.view_bill_details)
        pdf.clicked.connect(self.generate_bill_pdf)
        delete.clicked.connect(self.delete_bill)
        
        btns.addWidget(refresh)
        btns.addWidget(view)
        btns.addWidget(pdf)
        btns.addWidget(delete)
        layout.addLayout(btns)
        
        self.load_bills_history()
        return page

    def switch_to_bills_history(self):
        self.stack.setCurrentWidget(self.bills_history)
        self.load_bills_history()

    def load_bills_history(self):
        self.bills_history_table.setRowCount(0)
        bills = list(self.db.bills.find().sort('date', -1))
        
        for bill in bills:
            row = self.bills_history_table.rowCount()
            self.bills_history_table.insertRow(row)
            
            bill_id_item = QTableWidgetItem(str(bill['_id'])[:8] + "...")
            bill_id_item.setData(Qt.ItemDataRole.UserRole, str(bill['_id']))
            self.bills_history_table.setItem(row, 0, bill_id_item)
            self.bills_history_table.setItem(row, 1, QTableWidgetItem(bill['customer_name']))
            self.bills_history_table.setItem(row, 2, QTableWidgetItem(bill['customer_phone']))
            self.bills_history_table.setItem(row, 3, QTableWidgetItem(f"₹{bill['total']:.2f}"))
            date_str = bill['date'].strftime('%Y-%m-%d %H:%M') if isinstance(bill['date'], datetime) else str(bill['date'])
            self.bills_history_table.setItem(row, 4, QTableWidgetItem(date_str))

    def view_bill_details(self):
        row = self.bills_history_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select a bill first.")
            return
        
        bill_id = self.bills_history_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        bill = self.db.bills.find_one({'_id': ObjectId(bill_id)})
        
        dialog = QDialog(self)
        dialog.setWindowTitle("Bill Details")
        dialog.setFixedSize(600, 500)
        layout = QVBoxLayout(dialog)
        
        info_text = f"""
        <h2>Bill Details</h2>
        <p><b>Bill ID:</b> {str(bill['_id'])}</p>
        <p><b>Customer:</b> {bill['customer_name']}</p>
        <p><b>Phone:</b> {bill['customer_phone']}</p>
        <p><b>Date:</b> {bill['date'].strftime('%Y-%m-%d %H:%M:%S') if isinstance(bill['date'], datetime) else str(bill['date'])}</p>
        """
        
        info_label = QLabel(info_text)
        info_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(info_label)
        
        items_table = QTableWidget(len(bill['items']), 4)
        items_table.setHorizontalHeaderLabels(["Item", "Quantity", "Price", "Total"])
        items_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        
        for i, item in enumerate(bill['items']):
            items_table.setItem(i, 0, QTableWidgetItem(item['item_name']))
            items_table.setItem(i, 1, QTableWidgetItem(str(item['quantity'])))
            items_table.setItem(i, 2, QTableWidgetItem(f"₹{item['price']:.2f}"))
            items_table.setItem(i, 3, QTableWidgetItem(f"₹{item['total']:.2f}"))
        
        layout.addWidget(items_table)
        
        total_label = QLabel(f"<h3>Total: ₹{bill['total']:.2f}</h3>")
        total_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(total_label)
        
        close_btn = styled_button("Close")
        close_btn.clicked.connect(dialog.close)
        layout.addWidget(close_btn)
        
        dialog.exec()

    def delete_bill(self):
        row = self.bills_history_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select a bill first.")
            return
        
        reply = QMessageBox.question(
            self, 'Confirm Delete',
            'Are you sure you want to delete this bill?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            bill_id = self.bills_history_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.db.bills.delete_one({'_id': ObjectId(bill_id)})
            self.load_bills_history()
            self.refresh_dashboard()
            QMessageBox.information(self, "Success", "Bill deleted successfully!")

    def generate_bill_pdf(self):
        row = self.bills_history_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Error", "Please select a bill first.")
            return
        
        bill_id = self.bills_history_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        bill = self.db.bills.find_one({'_id': ObjectId(bill_id)})
        
        bills_dir = os.path.join(os.path.dirname(__file__), "bills")
        os.makedirs(bills_dir, exist_ok=True)
        
        bill_filename = f"bill_{str(bill['_id'])[:8]}_{bill['customer_name'].replace(' ', '_')}.pdf"
        file_path = os.path.join(bills_dir, bill_filename)
        
        self.create_pdf_bill(bill, file_path)
        
        reply = QMessageBox.question(
            self, 'PDF Generated',
            f'Bill PDF saved successfully!\n\nLocation: {file_path}\n\nWould you like to open it?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            import subprocess
            if sys.platform == 'darwin':
                subprocess.run(['open', file_path])
            elif sys.platform == 'win32':
                os.startfile(file_path)
            else:
                subprocess.run(['xdg-open', file_path])

    def number_to_words(self, num):
        ones = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine']
        tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']
        teens = ['Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 
                 'Seventeen', 'Eighteen', 'Nineteen']
        
        def convert_hundreds(n):
            result = ''
            if n >= 100:
                result += ones[n // 100] + ' Hundred '
                n %= 100
            if n >= 20:
                result += tens[n // 10] + ' '
                n %= 10
            elif n >= 10:
                result += teens[n - 10] + ' '
                return result
            if n > 0:
                result += ones[n] + ' '
            return result
        
        if num == 0:
            return 'Zero'
        
        rupees = int(num)
        paise = int((num - rupees) * 100)
        
        result = ''
        if rupees >= 10000000:
            result += convert_hundreds(rupees // 10000000) + 'Crore '
            rupees %= 10000000
        if rupees >= 100000:
            result += convert_hundreds(rupees // 100000) + 'Lakh '
            rupees %= 100000
        if rupees >= 1000:
            result += convert_hundreds(rupees // 1000) + 'Thousand '
            rupees %= 1000
        if rupees > 0:
            result += convert_hundreds(rupees)
        
        result = result.strip() + ' Rupees'
        if paise > 0:
            result += ' and ' + convert_hundreds(paise).strip() + ' Paise'
        
        return result.strip()

    # from jinja2 import Environment, FileSystemLoader
    # from weasyprint import HTML

    def create_pdf_bill(self, bill, file_path):
        template_path = os.path.join(os.path.dirname(__file__), "bill.html")
        env = Environment(loader=FileSystemLoader(os.path.dirname(template_path)))
        template = env.get_template("bill.html")

        # Build rows (15 fixed)
        rows = []
        idx = 1
        for item in bill.get("items", []):
            rows.append({
                "sno": idx,
                "model": item["item_name"],
                "qty": item["quantity"],
                "mrp": f"₹{item['mrp']:.2f}",
                "rate": f"₹{item['price']:.2f}",
                "amount": f"₹{item['total']:.2f}",
            })
            idx += 1

        # pad to 15
        while len(rows) < 70:
            rows.append({"sno": "", "model": "", "qty": "", "mrp": "", "rate": "", "amount": ""})

        # Render HTML
        html_content = template.render(
            customer_name=bill.get("customer_name", ""),
            customer_address=bill.get("customer_phone", ""),
            payment_mode="CASH/CARD/ONLINE PAYMENT",
            invoice_no=str(bill.get("_id", ""))[:8],
            bill_date=(bill.get("date").strftime("%d-%m-%Y") if isinstance(bill.get("date"), datetime) else str(bill.get("date", ""))),
            rows=rows,
            total=f"₹{bill.get('total', 0):.2f}",
            total_words=self.number_to_words(bill.get("total", 0))
        )

        # (optional) debug: write HTML to file for inspection
        # with open("/tmp/debug_invoice.html", "w", encoding="utf-8") as fh:
        #     fh.write(html_content)

        # Generate PDF
        HTML(string=html_content).write_pdf(file_path)



    def closeEvent(self, event):
        self.db.close()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = BillingApp()
    window.show()
    sys.exit(app.exec())