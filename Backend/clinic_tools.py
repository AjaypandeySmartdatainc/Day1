"""
clinic_tools.py  🏥
-------------------
Tools for the CLINIC industry.

Same idea as flower_tools.py:
  - each function is a tool the AI agent can call,
  - the docstring tells the LLM what the tool does,
  - there is no real clinic API, so we use fake data and log every action.
"""

from langchain_core.tools import tool

from action_logger import log_action

# ---------------- Fake database ----------------
# type of doctor -> doctor name
DOCTORS = {
    "general physician": "Dr. Sharma",
    "dentist": "Dr. Mehta",
    "dermatologist": "Dr. Kapoor",
    "pediatrician": "Dr. Iyer",
    "cardiologist": "Dr. Rao",
}

# every doctor works in these time slots
TIME_SLOTS = ["10:00 AM", "11:00 AM", "12:00 PM", "03:00 PM", "04:00 PM", "05:00 PM"]

# all appointments booked while the server is running: appointment_id -> details
APPOINTMENTS = {}


def get_free_slots(doctor_type: str, date: str) -> list:
    """Normal helper function (NOT a tool): returns the slots that are still free."""
    booked = [
        appt["time"]
        for appt in APPOINTMENTS.values()
        if appt["doctor_type"] == doctor_type and appt["date"] == date and appt["status"] == "BOOKED"
    ]
    return [slot for slot in TIME_SLOTS if slot not in booked]


# ---------------- Tools ----------------
@tool
def check_doctor_availability(doctor_type: str, date: str) -> str:
    """Check free appointment time slots for a type of doctor on a date.
    doctor_type: one of general physician, dentist, dermatologist, pediatrician, cardiologist.
    date: in YYYY-MM-DD format."""
    doctor_type = doctor_type.lower().strip()

    if doctor_type not in DOCTORS:
        return f"No '{doctor_type}' in our clinic. Available: {', '.join(DOCTORS)}."

    free_slots = get_free_slots(doctor_type, date)
    log_action("clinic", "CHECK_AVAILABILITY", {"doctor_type": doctor_type, "date": date, "free_slots": free_slots})

    if not free_slots:
        return f"{DOCTORS[doctor_type]} ({doctor_type}) is fully booked on {date}."
    return f"{DOCTORS[doctor_type]} ({doctor_type}) is free on {date} at: {', '.join(free_slots)}."


@tool
def book_appointment(patient_name: str, doctor_type: str, date: str, time: str) -> str:
    """Book a clinic appointment for a patient.
    doctor_type: one of general physician, dentist, dermatologist, pediatrician, cardiologist.
    date: in YYYY-MM-DD format.
    time: one of 10:00 AM, 11:00 AM, 12:00 PM, 03:00 PM, 04:00 PM, 05:00 PM."""
    doctor_type = doctor_type.lower().strip()

    if doctor_type not in DOCTORS:
        return f"No '{doctor_type}' in our clinic. Available: {', '.join(DOCTORS)}."
    if time not in TIME_SLOTS:
        return f"'{time}' is not a valid slot. Valid slots: {', '.join(TIME_SLOTS)}."
    if time not in get_free_slots(doctor_type, date):
        return f"The {time} slot on {date} is already booked. Please choose another time."

    appointment_id = f"APT-{1001 + len(APPOINTMENTS)}"
    appointment = {
        "appointment_id": appointment_id,
        "patient_name": patient_name,
        "doctor_type": doctor_type,
        "doctor_name": DOCTORS[doctor_type],
        "date": date,
        "time": time,
        "status": "BOOKED",
    }

    APPOINTMENTS[appointment_id] = appointment
    log_action("clinic", "BOOK_APPOINTMENT", appointment)

    return f"Appointment booked! ID: {appointment_id} with {DOCTORS[doctor_type]} on {date} at {time}."


@tool
def get_appointment_details(appointment_id: str) -> str:
    """Get the details of an appointment using its ID (like APT-1001)."""
    appointment = APPOINTMENTS.get(appointment_id.upper().strip())

    if appointment is None:
        return f"No appointment found with ID {appointment_id}."

    log_action("clinic", "GET_APPOINTMENT", appointment)
    return f"Appointment details: {appointment}"


@tool
def cancel_appointment(appointment_id: str) -> str:
    """Cancel a clinic appointment using its ID (like APT-1001)."""
    appointment = APPOINTMENTS.get(appointment_id.upper().strip())

    if appointment is None:
        return f"No appointment found with ID {appointment_id}."
    if appointment["status"] == "CANCELLED":
        return f"Appointment {appointment['appointment_id']} is already cancelled."

    appointment["status"] = "CANCELLED"
    log_action("clinic", "CANCEL_APPOINTMENT", appointment)

    return f"Appointment {appointment['appointment_id']} has been cancelled."


# The clinic agent gets ONLY these tools
clinic_tools = [check_doctor_availability, book_appointment, get_appointment_details, cancel_appointment]
