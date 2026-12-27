"""Initial commerce schema.

Revision ID: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("users",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("email",sa.String(320),nullable=False),sa.Column("password_hash",sa.String(255),nullable=False),sa.Column("city",sa.String(100),nullable=False),sa.Column("address",sa.String(500),nullable=False),sa.Column("diet",sa.String(24),nullable=False),sa.Column("allergens",sa.JSON(),nullable=False),sa.Column("budget_paise",sa.Integer(),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint("email"))
    op.create_index("ix_users_email","users",["email"])
    op.create_table("restaurants",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("name",sa.String(160),nullable=False),sa.Column("city",sa.String(100),nullable=False),sa.Column("cuisine",sa.String(80),nullable=False),sa.Column("rating",sa.Float(),nullable=False),sa.Column("latitude",sa.Float(),nullable=False),sa.Column("longitude",sa.Float(),nullable=False),sa.Column("open_hour",sa.Integer(),nullable=False),sa.Column("close_hour",sa.Integer(),nullable=False))
    op.create_index("ix_restaurants_city","restaurants",["city"])
    op.create_index("ix_restaurants_cuisine","restaurants",["cuisine"])
    op.create_table("dishes",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("restaurant_id",sa.Integer(),sa.ForeignKey("restaurants.id",ondelete="CASCADE"),nullable=False),sa.Column("name",sa.String(160),nullable=False),sa.Column("description",sa.String(600),nullable=False),sa.Column("price_paise",sa.Integer(),nullable=False),sa.Column("diet",sa.String(24),nullable=False),sa.Column("jain",sa.Boolean(),nullable=False),sa.Column("allergens",sa.JSON(),nullable=False),sa.Column("spice",sa.Integer(),nullable=False),sa.Column("prep_minutes",sa.Integer(),nullable=False))
    op.create_index("ix_dishes_restaurant_id","dishes",["restaurant_id"])
    op.create_table("carts",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),sa.Column("restaurant_id",sa.Integer(),sa.ForeignKey("restaurants.id"),nullable=True),sa.Column("version",sa.Integer(),nullable=False),sa.UniqueConstraint("user_id"))
    op.create_index("ix_carts_user_id","carts",["user_id"])
    op.create_table("cart_items",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("cart_id",sa.Integer(),sa.ForeignKey("carts.id",ondelete="CASCADE"),nullable=False),sa.Column("dish_id",sa.Integer(),sa.ForeignKey("dishes.id"),nullable=False),sa.Column("quantity",sa.Integer(),nullable=False),sa.UniqueConstraint("cart_id","dish_id"))
    op.create_index("ix_cart_items_cart_id","cart_items",["cart_id"])
    op.create_table("confirmations",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("token_hash",sa.String(64),nullable=False),sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),sa.Column("cart_version",sa.Integer(),nullable=False),sa.Column("profile_hash",sa.String(64),nullable=False),sa.Column("total_paise",sa.Integer(),nullable=False),sa.Column("expires_at",sa.DateTime(timezone=True),nullable=False),sa.Column("consumed_at",sa.DateTime(timezone=True),nullable=True),sa.UniqueConstraint("token_hash"))
    op.create_index("ix_confirmations_token_hash","confirmations",["token_hash"])
    op.create_index("ix_confirmations_user_id","confirmations",["user_id"])
    op.create_table("orders",sa.Column("id",sa.Integer(),primary_key=True),sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),sa.Column("status",sa.String(32),nullable=False),sa.Column("total_paise",sa.Integer(),nullable=False),sa.Column("address_snapshot",sa.String(500),nullable=False),sa.Column("items_snapshot",sa.JSON(),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),sa.Column("status_history",sa.JSON(),nullable=False),sa.Column("confirmation_id",sa.Integer(),sa.ForeignKey("confirmations.id"),nullable=False),sa.UniqueConstraint("confirmation_id"))
    op.create_index("ix_orders_user_id","orders",["user_id"])

def downgrade():
    op.drop_table("orders"); op.drop_index("ix_confirmations_user_id",table_name="confirmations"); op.drop_index("ix_confirmations_token_hash",table_name="confirmations"); op.drop_table("confirmations"); op.drop_index("ix_cart_items_cart_id",table_name="cart_items"); op.drop_table("cart_items"); op.drop_index("ix_carts_user_id",table_name="carts"); op.drop_table("carts"); op.drop_index("ix_dishes_restaurant_id",table_name="dishes"); op.drop_table("dishes"); op.drop_index("ix_restaurants_cuisine",table_name="restaurants"); op.drop_index("ix_restaurants_city",table_name="restaurants"); op.drop_table("restaurants"); op.drop_index("ix_users_email",table_name="users"); op.drop_table("users")
