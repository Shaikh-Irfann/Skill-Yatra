from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3, json, os

app = Flask(__name__)
app.secret_key = "supersecretkey"

# -------------------- Database Setup --------------------
def init_db():
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    # Users table
    c.execute("""CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'user'
                )""")
    # Progress table
    c.execute("""CREATE TABLE IF NOT EXISTS progress (
                user_id INTEGER,
                skill TEXT,
                level TEXT,
                score INTEGER
                )""")
    conn.commit()
    conn.close()

init_db()

# -------------------- Authentication --------------------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        role = request.form.get("role", "user")
        hashed_pw = generate_password_hash(password)

        try:
            conn = sqlite3.connect("users.db")
            c = conn.cursor()
            c.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                      (username, hashed_pw, role))
            conn.commit()
            conn.close()
            flash("Signup successful! Please login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username already exists.", "danger")
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = sqlite3.connect("users.db")
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username = ?", (username,))
        user = c.fetchone()
        conn.close()

        if user and check_password_hash(user[2], password):
            session["user_id"] = user[0]
            session["username"] = user[1]
            session["role"] = user[3]

            if user[3] == "admin":
                flash("Welcome Admin!", "success")
                return redirect(url_for("admin_dashboard"))
            else:
                flash("Login successful!", "success")
                return redirect(url_for("dashboard"))
        else:
            flash("Invalid username or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for("login"))

# -------------------- User Dashboard --------------------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login"))

    query = request.args.get("q", "").strip().lower()
    with open("skills.json") as f:
        skills = json.load(f)

    if query:
        skills = {name: data for name, data in skills.items() if query in name.lower()}
        if not skills:
            flash(f"No skills found for '{query}'", "info")

    return render_template("dashboard.html", username=session["username"], skills=skills)

# -------------------- Skill Roadmap --------------------
@app.route("/skill/<skill_name>")
def skill_view(skill_name):
    with open("skills.json") as f:
        skills = json.load(f)

    skill = skills.get(skill_name)
    if not skill:
        flash("Skill not found!", "danger")
        return redirect(url_for("dashboard"))

    return render_template("skill.html", skill_name=skill_name, skill=skill)

@app.route("/roadmap/<skill>/<level>")
def roadmap(skill, level):
    if level not in ["beginner", "intermediate", "advanced"]:
        flash("Invalid level!", "danger")
        return redirect(url_for("dashboard"))

    # Load both files
    with open("roadmap_data.json") as f:
        roadmap_data = json.load(f)

    with open("skills.json") as f:
        skills_data = json.load(f)

    # Get data for this skill
    skill_info = roadmap_data.get(skill, {}).get(level)
    resources = skills_data.get(skill, {}).get(level.capitalize(), [])  # Fix case (Beginner vs beginner)

    if not skill_info:
        flash("No roadmap data found for this skill and level.", "warning")
        return redirect(url_for("dashboard"))

    return render_template(
        f"roadmap/{level}.html",
        skill=skill,
        level=level,
        skill_info=skill_info,
        resources=resources
    )

# -------------------- Quiz & Progress --------------------
@app.route("/quiz/<skill>/<level>", methods=["GET", "POST"])
def quiz(skill, level):

    # Load quiz data
    with open("quizzes.json") as f:
        quizzes = json.load(f)

    questions = quizzes.get(skill, {}).get(level, [])
    if not questions:
        flash("Quiz not found!", "danger")
        return redirect(url_for("dashboard"))

    # ✅ GET → Show quiz normally
    if request.method == "GET":
        return render_template(
            "roadmap/quiz.html",
            skill=skill,
            level=level,
            questions=questions,
            result=False,
            user_answers={},
            total=len(questions)
        )

    # ✅ POST → Evaluate answers
    user_answers = {}
    score = 0

    for i, q in enumerate(questions):
        answer_key = f"question_{i}"
        user_choice = request.form.get(answer_key)
        user_answers[i] = user_choice

        if user_choice == q["answer"]:
            score += 1

    total = len(questions)

    # ✅ Determine next stage
    if level == "beginner":
        next_stage = "intermediate"
    elif level == "intermediate":
        next_stage = "advanced"
    else:
        next_stage = "complete"

    # ✅ Store attempt
    conn = sqlite3.connect("users.db")
    c = conn.cursor()
    c.execute(
        "INSERT INTO progress (user_id, skill, level, score) VALUES (?, ?, ?, ?)",
        (session["user_id"], skill, level, score)
    )
    conn.commit()
    conn.close()

    # ✅ MASTERED logic
    mastered = False
    if level == "advanced" and score >= 4:
        mastered = True

        conn = sqlite3.connect("users.db")
        c = conn.cursor()
        c.execute(
            "INSERT INTO progress (user_id, skill, level, score) VALUES (?, ?, ?, ?)",
            (session["user_id"], skill, "complete", score)
        )
        conn.commit()
        conn.close()

    # ✅ Result message
    if score >= 3:
        result_message = "✅ You passed this level!"
    else:
        result_message = "⚠️ You can move ahead, but consider improving."

    return render_template(
        "roadmap/quiz.html",
        skill=skill,
        level=level,
        questions=questions,
        result=True,
        user_answers=user_answers,
        score=score,
        total=total,
        mastered=mastered,
        next_stage=next_stage,
        result_message=result_message
    )

# ----------------- ADMIN LOGIN -----------------
@app.route('/admin', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        # Fixed credentials for admin
        if username == 'admin' and password == 'admin123':
            session['admin_logged_in'] = True
            flash("Welcome Admin!", "success")
            return redirect(url_for('admin_dashboard'))
        else:
            flash("Invalid admin credentials!", "danger")
            return redirect(url_for('admin_login'))

    return render_template('admin/admin_login.html')

# ----------------- ADMIN DASHBOARD -----------------
@app.route('/admin/dashboard')
def admin_dashboard():
    if not session.get('admin_logged_in'):
        flash("Please log in as admin first.", "warning")
        return redirect(url_for('admin_login'))
    return render_template('admin/admin_dashboard.html')

# ----------------- MANAGE SKILLS -----------------
@app.route('/admin/manage_skills')
def manage_skills():
    if not session.get('admin_logged_in'):
        return redirect(url_for('admin_login'))
    # Load skills data from skills.json to avoid using undefined variable
    try:
        with open("skills.json") as f:
            skills = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        skills = {}
    return render_template('admin/manage_skills.html', skills=skills)

# ----------------- VIEW USERS -----------------
@app.route("/admin/users")
def view_users():
    
    conn = sqlite3.connect("users.db")
    c = conn.cursor()

    # Get all users
    c.execute("SELECT id, username, role FROM users")
    users = c.fetchall()

    progress_data = {}
    completed_courses = {}

    for user in users:
        user_id = user[0]

        # Latest progress
        c.execute("""
            SELECT skill, level 
            FROM progress 
            WHERE user_id = ? 
            ORDER BY rowid DESC LIMIT 1
        """, (user_id,))
        latest = c.fetchone()
        progress_data[user_id] = latest  # may be None

        # Completed skills: look for level = 'complete'
        c.execute("""
            SELECT skill FROM progress 
            WHERE user_id = ? AND level = 'complete'
            GROUP BY skill
        """, (user_id,))
        completed = [row[0] for row in c.fetchall()]
        completed_courses[user_id] = completed

    conn.close()

    return render_template("admin/view_users.html",
                           users=users,
                           progress=progress_data,
                           completed=completed_courses)

# ----------------- ADMIN LOGOUT -----------------
@app.route('/admin/logout')
def admin_logout():
    session.pop('admin_logged_in', None)
    flash("Admin logged out successfully.", "info")
    return redirect(url_for('admin_login'))
# -------------------- About --------------------
@app.route("/about")
def about():
    return render_template("about.html")
# -------------------- Root --------------------
@app.route("/")
def home():
    return redirect(url_for("login"))
# -------------------- Run App --------------------
if __name__ == "__main__":
    app.run(debug=True)
